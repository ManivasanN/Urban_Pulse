import streamlit as st
import pandas as pd
import plotly.express as px

from sqlalchemy import create_engine, text


# ==========================================================
# 1. PAGE CONFIGURATION
# ==========================================================

st.set_page_config(
    page_title="Urban Pulse | NYC 311",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("📊 Urban Pulse")
st.caption(
    "NYC 311 Service Request Analytics | Explore complaint patterns, agency workload and resolution time"
)


# ==========================================================
# 2. DATABASE CONNECTION
# ==========================================================

@st.cache_resource
def get_engine():

    engine = create_engine(
        "postgresql+psycopg2://postgres:mv34@localhost:5432/urban_pulse_db",
        pool_pre_ping=True
    )

    return engine


engine = get_engine()


# ==========================================================
# 3. SQL FUNCTION
# ==========================================================

def run_sql(query, params=None):

    try:

        with engine.connect() as conn:

            df = pd.read_sql(
                text(query),
                conn,
                params=params or {}
            )

        return df

    except Exception as e:

        st.error("Error executing SQL query.")
        st.code(str(e))
        return None


# ==========================================================
# 4. TEST DATABASE CONNECTION
# ==========================================================

connection_result = run_sql("""
    SELECT COUNT(*) AS total_records
    FROM public.service_requests;
""")

if connection_result is None:
    st.error("Unable to connect to the database. Check your password and database.")
    st.stop()

total_database_records = int(connection_result.iloc[0]["total_records"])

if total_database_records == 0:
    st.warning("No records found in the database.")
    st.stop()


# ==========================================================
# 5. SIDEBAR FILTERS
# ==========================================================

st.sidebar.title("Urban Pulse")
st.sidebar.subheader("Dashboard Filters")

date_data = run_sql("""
    SELECT
        MIN(created_date)::date AS min_date,
        MAX(created_date)::date AS max_date
    FROM public.service_requests;
""")

if date_data is None or pd.isna(date_data.iloc[0]["min_date"]):
    st.error("No valid created dates found.")
    st.stop()

min_date = date_data.iloc[0]["min_date"]
max_date = date_data.iloc[0]["max_date"]

date_range = st.sidebar.date_input(
    "Created Date",
    value=(min_date, max_date),
    min_value=min_date,
    max_value=max_date
)

borough_data = run_sql("""
    SELECT DISTINCT borough
    FROM public.service_requests
    WHERE borough IS NOT NULL
    ORDER BY borough;
""")

if borough_data is None:
    st.stop()

borough_options = borough_data["borough"].tolist()

selected_boroughs = st.sidebar.multiselect(
    "Borough",
    borough_options
)

complaint_data = run_sql("""
    SELECT DISTINCT complaint_type
    FROM public.service_requests
    WHERE complaint_type IS NOT NULL
    ORDER BY complaint_type;
""")

if complaint_data is None:
    st.stop()

complaint_options = complaint_data["complaint_type"].tolist()

selected_complaints = st.sidebar.multiselect(
    "Complaint Type",
    complaint_options
)


# ==========================================================
# 6. COMMON FILTER CONDITIONS
# ==========================================================

conditions = []
params = {}

if isinstance(date_range, (tuple, list)) and len(date_range) == 2:

    if date_range[0] and date_range[1]:

        conditions.append(
            "created_date::date BETWEEN :start_date AND :end_date"
        )

        params["start_date"] = date_range[0]
        params["end_date"] = date_range[1]

if selected_boroughs:
    conditions.append("borough = ANY(:boroughs)")
    params["boroughs"] = selected_boroughs

if selected_complaints:
    conditions.append("complaint_type = ANY(:complaints)")
    params["complaints"] = selected_complaints

WHERE_CLAUSE = " AND ".join(conditions) if conditions else "1=1"


def filtered_query(query):
    return query.format(where=WHERE_CLAUSE)


# ==========================================================
# 7. FIVE DASHBOARD KPIs
# ==========================================================

st.subheader("Dashboard KPIs")

kpi_query = filtered_query("""
    SELECT
        COUNT(DISTINCT unique_key) AS total_requests,

        COUNT(*) FILTER (
            WHERE is_closed = 1
        ) AS closed_requests,

        COUNT(*) FILTER (
            WHERE is_closed IS DISTINCT FROM 1
        ) AS open_requests,

        ROUND(
            (
                COUNT(*) FILTER (WHERE is_closed = 1) * 100.0
                / NULLIF(COUNT(*), 0)
            )::numeric, 2
        ) AS recorded_closure,

        ROUND(
            PERCENTILE_CONT(0.5)
            WITHIN GROUP (ORDER BY resolution_hours)::numeric,
            2
        ) AS median_resolution,

        ROUND(
            (
                COUNT(*) FILTER (WHERE resolution_hours > 72) * 100.0
                / NULLIF(
                    COUNT(*) FILTER (
                        WHERE resolution_hours IS NOT NULL
                          AND resolution_hours >= 0
                    ), 0
                )
            )::numeric, 2
        ) AS over_72_percentage

    FROM public.service_requests
    WHERE {where};
""")

kpi_data = run_sql(kpi_query, params)

if kpi_data is None:
    st.stop()

kpi = kpi_data.iloc[0]

k1, k2, k3, k4, k5 = st.columns(5)

k1.metric("Total Requests", f"{int(kpi['total_requests']):,}")
k2.metric("Recorded Closure", f"{kpi['recorded_closure'] or 0}%")
k3.metric("Open Requests", f"{int(kpi['open_requests']):,}")
k4.metric(
    "Median Resolution",
    f"{kpi['median_resolution']} hrs"
    if pd.notna(kpi["median_resolution"]) else "N/A"
)
k5.metric("Over 72 Hours", f"{kpi['over_72_percentage'] or 0}%")

st.caption(
    "NYC 311 service requests Key Performance Indicators"
)

st.divider()


# ==========================================================
# 8. SIDEBAR NAVIGATION
# ==========================================================

tasks = [
    "1. Total distinct request volume",
    "2. Top 10 complaint categories",
    "3. Agency workload distribution",
    "4. Request volume by borough",
    "5. Monthly request trend",
    "6. Demand by weekday and hour",
    "7. Request status distribution",
    "8. Resolution duration statistics",
    "9. Resolution by complaint category",
    "10. Resolution by agency",
    "11. IQR outlier investigation",
    "12. Resolution skewness and distribution",
    "13. Geographic complaint concentration",
    "14. Recorded closure-rate comparison",
    "15. High-volume and long-duration categories"
]

selected_task = st.sidebar.radio("Navigation", ["Home Dashboard"] + tasks)


# ==========================================================
# 9. DISPLAY FUNCTIONS
# ==========================================================

pending_result = None


def show_results(df):
    """Validate and queue the result table so it appears after its chart."""
    global pending_result

    if df is None or df.empty:
        pending_result = None
        st.warning("No data available for the selected filters.")
        return False

    pending_result = df.copy()
    return True


def show_chart(fig):
    """Display the visualization first, followed by its supporting data."""
    global pending_result

    # st.subheader("Visualization")
    st.plotly_chart(fig, use_container_width=True)

    if pending_result is not None:
        # st.subheader("Data / Results")
        st.dataframe(
            pending_result,
            use_container_width=True,
            hide_index=True
        )
        pending_result = None


def show_insight(message):

    st.subheader("Insight")
    st.info(message)


# ==========================================================
# HOME DASHBOARD — OVERALL PROJECT OVERVIEW
# ==========================================================

if selected_task == "Home Dashboard":

    st.header("Dashboard")

    home_queries = {
        "complaints": filtered_query("""
            SELECT complaint_type, COUNT(*) AS total_requests
            FROM public.service_requests
            WHERE {where} AND complaint_type IS NOT NULL
            GROUP BY complaint_type
            ORDER BY total_requests DESC LIMIT 8;
        """),
        "agencies": filtered_query("""
            SELECT agency, COUNT(*) AS total_requests
            FROM public.service_requests
            WHERE {where} AND agency IS NOT NULL
            GROUP BY agency ORDER BY total_requests DESC LIMIT 8;
        """),
        "boroughs": filtered_query("""
            SELECT borough, COUNT(*) AS total_requests
            FROM public.service_requests
            WHERE {where} AND borough IS NOT NULL
            GROUP BY borough ORDER BY total_requests DESC;
        """),
        "daily": filtered_query("""
            SELECT created_date::date AS request_date, COUNT(*) AS total_requests
            FROM public.service_requests
            WHERE {where}
            GROUP BY created_date::date ORDER BY request_date;
        """),
        "status": filtered_query("""
            SELECT status, COUNT(*) AS total_requests
            FROM public.service_requests
            WHERE {where} AND status IS NOT NULL
            GROUP BY status ORDER BY total_requests DESC;
        """),
        "resolution": filtered_query("""
            SELECT resolution_hours
            FROM public.service_requests
            WHERE {where} AND resolution_hours IS NOT NULL
              AND resolution_hours >= 0;
        """)
    }

    home_data = {name: run_sql(query, params) for name, query in home_queries.items()}

    if any(value is None for value in home_data.values()):
        st.warning("Some overview charts could not be loaded. Check the SQL error above.")
    else:
        left, right = st.columns(2)

        with left:
            if not home_data["complaints"].empty:
                fig = px.bar(
                    home_data["complaints"].sort_values("total_requests"),
                    x="total_requests", y="complaint_type", orientation="h",
                    title="Top Complaint Categories"
                )
                st.plotly_chart(fig, use_container_width=True)

            if not home_data["boroughs"].empty:
                fig = px.pie(
                    home_data["boroughs"], names="borough", values="total_requests",
                    title="Requests by Borough", hole=0.35
                )
                st.plotly_chart(fig, use_container_width=True)

            if not home_data["daily"].empty:
                fig = px.line(
                    home_data["daily"], x="request_date", y="total_requests",
                    markers=True, title="Daily Request Trend"
                )
                st.plotly_chart(fig, use_container_width=True)

        with right:
            if not home_data["agencies"].empty:
                fig = px.bar(
                    home_data["agencies"].sort_values("total_requests"),
                    x="total_requests", y="agency", orientation="h",
                    title="Agency Workload"
                )
                st.plotly_chart(fig, use_container_width=True)

            if not home_data["status"].empty:
                fig = px.pie(
                    home_data["status"], names="status", values="total_requests",
                    title="Request Status Distribution", hole=0.35
                )
                st.plotly_chart(fig, use_container_width=True)

            if not home_data["resolution"].empty:
                fig = px.histogram(
                    home_data["resolution"], x="resolution_hours", nbins=40,
                    title="Resolution Time Distribution",
                    labels={"resolution_hours": "Resolution Time (Hours)"}
                )
                st.plotly_chart(fig, use_container_width=True)

        st.subheader("Insights")
        insight_cols = st.columns(3)
        complaint_df = home_data["complaints"]
        agency_df = home_data["agencies"]
        borough_df = home_data["boroughs"]
        # daily_df = home_data["daily"]
        # resolution_df = home_data["resolution"]

        if not complaint_df.empty:
            top = complaint_df.iloc[0]
            insight_cols[0].info(
                f"**Most common complaint**\n\n{top['complaint_type']} "
                f"({int(top['total_requests']):,} requests)."
            )
        if not agency_df.empty:
            top = agency_df.iloc[0]
            insight_cols[1].info(
                f"**Highest agency workload**\n\n{top['agency']} "
                f"({int(top['total_requests']):,} requests)."
            )
        if not borough_df.empty:
            top = borough_df.iloc[0]
            insight_cols[2].info(
                f"**Highest borough volume**\n\n{top['borough']} "
                f"({int(top['total_requests']):,} requests)."
            )

        # extra_cols = st.columns(2)
        # if not daily_df.empty:
        #     peak = daily_df.loc[daily_df["total_requests"].idxmax()]
        #     extra_cols[0].info(
        #         f"**Busiest recorded day:** {peak['request_date']} "
        #         f"with {int(peak['total_requests']):,} requests."
        #     )
        # if not resolution_df.empty:
        #     median_hours = resolution_df["resolution_hours"].median()
        #     extra_cols[1].info(
        #         f"**Median recorded resolution:** {median_hours:.2f} hours "
        #         "for requests with a valid resolution time."
        #     )

    st.caption(
        "These are descriptive findings from the selected records. They show "
        "recorded patterns and do not, by themselves, explain the causes of complaints "
        "or measure citizen satisfaction."
    )


# ==========================================================
# TASK 1 — TOTAL REQUESTS
# ==========================================================

elif selected_task == tasks[0]:

    st.header("Total distinct request volume")
    st.caption("Counts unique request identifiers after applying the dashboard filters.")

    query = filtered_query("""
        SELECT COUNT(DISTINCT unique_key) AS total_requests
        FROM public.service_requests
        WHERE {where};
    """)

    result = run_sql(query, params)

    if show_results(result):

        total = int(result.iloc[0]["total_requests"])

        fig = px.bar(
            result,
            x=["Total Requests"],
            y="total_requests",
            text="total_requests",
            title="Total Unique Service Requests"
        )

        # # show_chart(fig)
        # # show_insight(
        #     f"The filtered dataset contains {total:,} unique NYC 311 service requests."
        # )


# ==========================================================
# TASK 2 — COMPLAINT CATEGORIES
# ==========================================================

elif selected_task == tasks[1]:

    st.header("Top 10 complaint categories")

    query = filtered_query("""
        SELECT
            complaint_type,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
          AND complaint_type IS NOT NULL
        GROUP BY complaint_type
        ORDER BY total_requests DESC
        LIMIT 10;
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.bar(
            result.sort_values("total_requests"),
            x="total_requests",
            y="complaint_type",
            orientation="h",
            title="Top 10 Complaint Categories"
        )

        show_chart(fig)
        top = result.iloc[0]

        show_insight(
            f"{top['complaint_type']} is the most frequently recorded complaint, "
            f"with {int(top['total_requests']):,} requests."
        )


# ==========================================================
# TASK 3 — AGENCY WORKLOAD
# ==========================================================

elif selected_task == tasks[2]:

    st.header("Agency workload distribution")

    query = filtered_query("""
        SELECT
            agency,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
          AND agency IS NOT NULL
        GROUP BY agency
        ORDER BY total_requests DESC;
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.bar(
            result.sort_values("total_requests"),
            x="total_requests",
            y="agency",
            orientation="h",
            title="Request Workload by Agency"
        )

        show_chart(fig)
        top = result.iloc[0]

        show_insight(
            f"{top['agency']} handles the highest recorded request volume, "
            f"with {int(top['total_requests']):,} requests."
        )


# ==========================================================
# TASK 4 — BOROUGH ANALYSIS
# ==========================================================

elif selected_task == tasks[3]:

    st.header("Request volume by borough")

    query = filtered_query("""
        SELECT
            borough,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
        GROUP BY borough
        ORDER BY total_requests DESC;
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.bar(
            result,
            x="borough",
            y="total_requests",
            title="Requests by Borough"
        )

        show_chart(fig)
        top = result.iloc[0]

        show_insight(
            f"{top['borough']} has the highest recorded complaint volume "
            f"with {int(top['total_requests']):,} requests."
        )


# ==========================================================
# TASK 5 — DAILY REQUEST TREND
# ==========================================================

elif selected_task == tasks[4]:

    st.header("Monthly request trend")


    query = filtered_query("""
        SELECT
            TO_CHAR(
                DATE_TRUNC('month', created_date),
                'YYYY-MM'
            ) AS month,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
        GROUP BY DATE_TRUNC('month', created_date)
        ORDER BY DATE_TRUNC('month', created_date);
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.line(
            result,
            x="month",
            y="total_requests",
            markers=True,
            title="Monthly Request Trend"
        )

        show_chart(fig)



    query = filtered_query("""
        SELECT
            created_date::date AS request_date,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
        GROUP BY created_date::date
        ORDER BY request_date;
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.line(
            result,
            x="request_date",
            y="total_requests",
            markers=True,
            title="Daily NYC 311 Request Trend",
            labels={
                "request_date": "Request Date",
                "total_requests": "Total Requests"
            }
        )

        show_chart(fig)

        peak = result.loc[result["total_requests"].idxmax()]

        show_insight(
            f"The highest daily request volume occurred on "
            f"{peak['request_date']}, with "
            f"{int(peak['total_requests']):,} requests. "
            "The dataset covers a short period, so this chart describes "
            "daily variation rather than long-term monthly seasonality."
        )


#
# ==========================================================
# TASK 6 — WEEKDAY AND HOUR DEMAND
# ==========================================================

elif selected_task == tasks[5]:

    st.header("Demand by Weekday and Hour")

    
    # 3. WEEKDAY AND HOUR HEATMAP QUERY
    # ------------------------------------------------------

    heatmap_query = filtered_query("""
        SELECT
            created_weekday,
            created_hour,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
        GROUP BY created_weekday, created_hour
        ORDER BY total_requests DESC;
    """)

    heatmap_result = run_sql(heatmap_query, params)

    
    # 6. WEEKDAY AND HOUR HEATMAP
    # ------------------------------------------------------

    st.subheader("Demand by Weekday and Hour")

    if (
        heatmap_result is not None
        and not heatmap_result.empty
    ):

        # Arrange weekdays in correct order

        weekday_order = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday"
        ]

        # Convert query results into heatmap format

        heatmap_data = heatmap_result.pivot_table(
            index="created_weekday",
            columns="created_hour",
            values="total_requests",
            aggfunc="sum",
            fill_value=0
        )

        # Ensure weekdays and hours appear in correct order

        heatmap_data = heatmap_data.reindex(
            index=weekday_order,
            columns=range(24),
            fill_value=0
        )

        # Create heatmap

        fig = px.imshow(
            heatmap_data,
            x=list(range(24)),
            y=weekday_order,
            color_continuous_scale="Blues",
            aspect="auto",
            text_auto=False,
            title="Request Demand by Weekday and Hour",
            labels={
                "x": "Hour of Day",
                "y": "Weekday",
                "color": "Total Requests"
            }
        )

        fig.update_xaxes(
            tickmode="linear",
            dtick=1
        )

        show_results(heatmap_result)

        show_chart(fig)

    else:
        st.warning("No heatmap data available for the selected filters.")

    show_insight("Darker cells represent weekday and hour combinations with higher recorded request volume.")
# ==========================================================
# TASK 7 — REQUEST STATUS
# ==========================================================

elif selected_task == tasks[6]:

    st.header("Request Status distribution")

    query = filtered_query("""
        SELECT
            status,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
        GROUP BY status
        ORDER BY total_requests DESC;
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.pie(
            result,
            names="status",
            values="total_requests",
            title="Request Status Distribution",
            hole=0.3
        )

        fig.update_traces(textinfo="label+percent")
        show_chart(fig)

        top = result.iloc[0]

        show_insight(
            f"{top['status']} is the most common recorded status, "
            f"with {int(top['total_requests']):,} requests. "
            "Status is not a measure of citizen satisfaction."
        )


# ==========================================================
# TASK 8 — RESOLUTION STATISTICS
# ==========================================================

elif selected_task == tasks[7]:

    st.header("Resolution duration statistics")

    query = filtered_query("""
        SELECT
            COUNT(resolution_hours) AS valid_records,
            ROUND(AVG(resolution_hours)::numeric, 2) AS mean_hours,

            ROUND(
                PERCENTILE_CONT(0.5)
                WITHIN GROUP (ORDER BY resolution_hours)::numeric, 2
            ) AS median_hours,

            MODE() WITHIN GROUP (ORDER BY resolution_hours) AS mode_hours,
            ROUND(MIN(resolution_hours)::numeric, 2) AS minimum_hours,
            ROUND(MAX(resolution_hours)::numeric, 2) AS maximum_hours,
            ROUND(STDDEV_POP(resolution_hours)::numeric, 2) AS std_deviation,

            ROUND(
                PERCENTILE_CONT(0.25)
                WITHIN GROUP (ORDER BY resolution_hours)::numeric, 2
            ) AS q1,

            ROUND(
                PERCENTILE_CONT(0.75)
                WITHIN GROUP (ORDER BY resolution_hours)::numeric, 2
            ) AS q3

        FROM public.service_requests
        WHERE {where}
          AND resolution_hours IS NOT NULL
          AND resolution_hours >= 0;
    """)

    result = run_sql(query, params)

    if show_results(result):

        row = result.iloc[0]

        values = pd.DataFrame({
            "Statistic": [
                "Mean", "Median", "Mode", "Minimum",
                "Maximum", "Standard Deviation", "Q1", "Q3"
            ],
            "Hours": [
                row["mean_hours"], row["median_hours"], row["mode_hours"],
                row["minimum_hours"], row["maximum_hours"],
                row["std_deviation"], row["q1"], row["q3"]
            ]
        })

        fig = px.bar(
            values,
            x="Statistic",
            y="Hours",
            title="Resolution Statistics"
        )

        show_chart(fig)

        distribution_query = filtered_query("""
            SELECT resolution_hours
            FROM public.service_requests
            WHERE {where}
              AND resolution_hours IS NOT NULL
              AND resolution_hours >= 0;
        """)

        distribution = run_sql(distribution_query, params)

        if distribution is not None and not distribution.empty:

            fig = px.box(
                distribution,
                y="resolution_hours",
                title="Resolution Time Distribution",
                points="outliers",
                labels={"resolution_hours": "Resolution Time (Hours)"}
            )

            show_chart(fig)

        show_insight(
            f"The mean resolution is {row['mean_hours']} hours, while the "
            f"median is {row['median_hours']} hours. A higher mean than "
            "median indicates that longer cases influence the average."
        )


# ==========================================================
# TASK 9 — RESOLUTION BY COMPLAINT
# ==========================================================

elif selected_task == tasks[8]:

    st.header("Resolution by Complaint Category")

    query = filtered_query("""
        SELECT
            complaint_type,
            COUNT(*) AS total_requests,
            ROUND(
                PERCENTILE_CONT(0.5)
                WITHIN GROUP (ORDER BY resolution_hours)::numeric, 2
            ) AS median_resolution_hours
        FROM public.service_requests
        WHERE {where}
          AND complaint_type IS NOT NULL
          AND resolution_hours IS NOT NULL
          AND resolution_hours >= 0
        GROUP BY complaint_type
        HAVING COUNT(*) >= 30
        ORDER BY median_resolution_hours DESC
        LIMIT 15;
    """)

    result = run_sql(query, params)

    if show_results(result):

        chart_data = result.sort_values(
            "median_resolution_hours",
            ascending=True
        )

        fig = px.bar(
            chart_data,
            x="median_resolution_hours",
            y="complaint_type",
            orientation="h",
            title="Top 15 Complaint Categories by Median Resolution Time",
            labels={
                "complaint_type": "Complaint Type",
                "median_resolution_hours": "Median Resolution (Hours)"
            },
            hover_data=["total_requests"]
        )

        show_chart(fig)

        top = result.iloc[0]

        show_insight(
            f"{top['complaint_type']} has the highest median resolution time "
            f"of {top['median_resolution_hours']} hours among the displayed "
            "categories. Request counts should also be considered."
        )


# ==========================================================
# TASK 10 — RESOLUTION BY AGENCY
# ==========================================================

elif selected_task == tasks[9]:

    st.header("Resolution by Agency")

    query = filtered_query("""
        SELECT
            agency,
            COUNT(*) AS total_requests,
            ROUND(
                PERCENTILE_CONT(0.5)
                WITHIN GROUP (ORDER BY resolution_hours)::numeric, 2
            ) AS median_resolution_hours
        FROM public.service_requests
        WHERE {where}
          AND agency IS NOT NULL
          AND resolution_hours IS NOT NULL
          AND resolution_hours >= 0
        GROUP BY agency
        HAVING COUNT(*) >= 30
        ORDER BY median_resolution_hours DESC;
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.bar(
            result.sort_values("median_resolution_hours", ascending=True),
            x="median_resolution_hours",
            y="agency",
            orientation="h",
            title="Median Resolution Time by Agency",
            labels={
                "agency": "Agency",
                "median_resolution_hours": "Median Resolution (Hours)"
            },
            hover_data=["total_requests"]
        )

        show_chart(fig)

        top = result.iloc[0]

        show_insight(
            f"{top['agency']} has the highest median resolution duration "
            f"at {top['median_resolution_hours']} hours among the agencies "
            "shown. Agencies may handle different request types, so this "
            "does not establish a performance ranking."
        )


# ==========================================================
# TASK 11 — IQR OUTLIER ANALYSIS
# ==========================================================

elif selected_task == tasks[10]:

    st.header("IQR outlier investigation")

    query = filtered_query("""
        WITH valid_data AS (
            SELECT resolution_hours
            FROM public.service_requests
            WHERE {where}
              AND resolution_hours IS NOT NULL
              AND resolution_hours >= 0
        ),

        quartiles AS (
            SELECT
                PERCENTILE_CONT(0.25)
                    WITHIN GROUP (ORDER BY resolution_hours) AS q1,
                PERCENTILE_CONT(0.75)
                    WITHIN GROUP (ORDER BY resolution_hours) AS q3
            FROM valid_data
        ),

        bounds AS (
            SELECT
                q1,
                q3,
                q3 - q1 AS iqr,
                q1 - 1.5 * (q3 - q1) AS lower_bound,
                q3 + 1.5 * (q3 - q1) AS upper_bound
            FROM quartiles
        )

        SELECT
            ROUND(q1::numeric, 2) AS q1,
            ROUND(q3::numeric, 2) AS q3,
            ROUND(iqr::numeric, 2) AS iqr,
            ROUND(lower_bound::numeric, 2) AS lower_bound,
            ROUND(upper_bound::numeric, 2) AS upper_bound,
            COUNT(*) AS total_valid_records,

            COUNT(*) FILTER (
                WHERE resolution_hours < lower_bound
                   OR resolution_hours > upper_bound
            ) AS outlier_count,

            ROUND(
                (
                    COUNT(*) FILTER (
                        WHERE resolution_hours < lower_bound
                           OR resolution_hours > upper_bound
                    ) * 100.0 / NULLIF(COUNT(*), 0)
                )::numeric, 2
            ) AS outlier_percentage

        FROM valid_data
        CROSS JOIN bounds
        GROUP BY q1, q3, iqr, lower_bound, upper_bound;
    """)

    result = run_sql(query, params)

    if show_results(result):

        row = result.iloc[0]

        distribution_query = filtered_query("""
            SELECT resolution_hours
            FROM public.service_requests
            WHERE {where}
              AND resolution_hours IS NOT NULL
              AND resolution_hours >= 0;
        """)

        distribution = run_sql(distribution_query, params)

        if distribution is not None and not distribution.empty:

            fig = px.box(
                distribution,
                y="resolution_hours",
                title="IQR Outlier Investigation",
                labels={"resolution_hours": "Resolution Time (Hours)"},
                points="outliers"
            )

            show_chart(fig)

        show_insight(
            f"{int(row['outlier_count']):,} records "
            f"({row['outlier_percentage']}%) are identified as IQR outliers. "
            f"The upper IQR boundary is {row['upper_bound']} hours. "
            "These unusually long cases should be investigated rather than "
            "automatically removed."
        )


# ==========================================================
# TASK 12 — SKEWNESS AND DISTRIBUTION
# ==========================================================

elif selected_task == tasks[11]:

    st.header("Resolution skewness and distribution")

    query = filtered_query("""
        WITH valid_data AS (
            SELECT resolution_hours
            FROM public.service_requests
            WHERE {where}
              AND resolution_hours IS NOT NULL
              AND resolution_hours >= 0
        ),

        stat AS (
            SELECT
                AVG(resolution_hours) AS mean_hours,
                STDDEV_POP(resolution_hours) AS std_deviation,
                PERCENTILE_CONT(0.5)
                    WITHIN GROUP (ORDER BY resolution_hours) AS median_hours
            FROM valid_data
        )

        SELECT
            ROUND(mean_hours::numeric, 2) AS mean_hours,
            ROUND(median_hours::numeric, 2) AS median_hours,
            ROUND(std_deviation::numeric, 2) AS std_deviation,

            ROUND(
                AVG(
                    POWER(
                        (resolution_hours - mean_hours)
                        / NULLIF(std_deviation, 0),
                        3
                    )
                )::numeric, 4
            ) AS skewness

        FROM valid_data
        CROSS JOIN stat
        GROUP BY mean_hours, median_hours, std_deviation;
    """)

    result = run_sql(query, params)

    if show_results(result):

        row = result.iloc[0]

        chart_data = pd.DataFrame({
            "Metric": ["Mean", "Median"],
            "Hours": [row["mean_hours"], row["median_hours"]]
        })

        fig = px.bar(
            chart_data,
            x="Metric",
            y="Hours",
            title="Mean vs Median Resolution Time"
        )

        show_chart(fig)

        distribution_query = filtered_query("""
            SELECT resolution_hours
            FROM public.service_requests
            WHERE {where}
              AND resolution_hours IS NOT NULL
              AND resolution_hours >= 0;
        """)

        distribution = run_sql(distribution_query, params)

        if distribution is not None and not distribution.empty:

            fig = px.histogram(
                distribution,
                x="resolution_hours",
                nbins=50,
                title="Distribution of Resolution Hours",
                labels={
                    "resolution_hours": "Resolution Time (Hours)",
                    "count": "Number of Requests"
                }
            )

            show_chart(fig)

        skewness = float(row["skewness"])

        if skewness > 0:
            shape = "positively skewed (right-skewed)"
        elif skewness < 0:
            shape = "negatively skewed (left-skewed)"
        else:
            shape = "approximately symmetric"

        show_insight(
            f"The resolution-time distribution is {shape}, with a skewness "
            f"value of {skewness}. The mean is {row['mean_hours']} hours "
            f"and the median is {row['median_hours']} hours."
        )


# ==========================================================
# TASK 13 — GEOGRAPHIC CONCENTRATION
# ==========================================================

elif selected_task == tasks[12]:

    st.header("Geographic complaint concentration")

    borough_query = filtered_query("""
        SELECT
            borough,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
        GROUP BY borough
        ORDER BY total_requests DESC;
    """)

    borough_result = run_sql(borough_query, params)

    st.subheader("Requests by Borough")

    if show_results(borough_result):

        fig = px.bar(
            borough_result,
            x="borough",
            y="total_requests",
            title="Geographic Distribution by Borough"
        )

        show_chart(fig)

    hotspot_query = filtered_query("""
        SELECT
            ROUND(latitude::numeric, 3)::double precision AS lat,
            ROUND(longitude::numeric, 3)::double precision AS lon,
            COUNT(*) AS total_requests
        FROM public.service_requests
        WHERE {where}
          AND latitude IS NOT NULL
          AND longitude IS NOT NULL
        GROUP BY
            ROUND(latitude::numeric, 3),
            ROUND(longitude::numeric, 3)
        ORDER BY total_requests DESC
        LIMIT 1000;
    """)

    hotspot_result = run_sql(hotspot_query, params)

    st.subheader("Complaint Location Map")

    if hotspot_result is not None and not hotspot_result.empty:

        st.caption(f"Coordinate clusters displayed: {len(hotspot_result):,}")
        st.map(hotspot_result[["lat", "lon"]], zoom=9)

        st.subheader("Top Coordinate Clusters")
        show_results(hotspot_result.head(10))

        top = hotspot_result.iloc[0]

        show_insight(
            f"The most concentrated coordinate cluster contains "
            f"{int(top['total_requests']):,} requests. Rounded coordinates "
            "represent approximate reporting clusters, not complaint severity."
        )

    else:
        st.warning("No valid coordinates found for these filters.")


# ==========================================================
# TASK 14 — AGENCY CLOSURE RATE
# ==========================================================

elif selected_task == tasks[13]:

    st.header("Recorded closure-rate comparison")

    query = filtered_query("""
        SELECT
            agency,
            COUNT(*) AS total_requests,
            COUNT(is_closed) AS records_with_closure_flag,
            COUNT(*) FILTER (WHERE is_closed = 1) AS closed_requests,

            ROUND(
                (
                    COUNT(*) FILTER (WHERE is_closed = 1)::numeric
                    / NULLIF(COUNT(is_closed), 0)
                ) * 100, 2
            ) AS closure_rate

        FROM public.service_requests
        WHERE {where}
          AND agency IS NOT NULL
        GROUP BY agency
        ORDER BY closure_rate DESC NULLS LAST;
    """)

    result = run_sql(query, params)

    if show_results(result):

        fig = px.bar(
            result.sort_values("closure_rate",ascending=False,na_position="first"),
            x="agency",
            y="closure_rate",
            title="Recorded Closure Rate by Agency",
            labels={"closure_rate": "Closure Rate (%)"},
            hover_data=["total_requests", "closed_requests"]
        )

        show_chart(fig)

        top = result.dropna(subset=["closure_rate"]).iloc[0]

        show_insight(
            f"{top['agency']} has the highest recorded closure rate at "
            f"{top['closure_rate']}%. Closure rate describes recorded "
            "closure status and does not establish service quality."
        )


# ==========================================================
# TASK 15 — HIGH VOLUME AND LONG DURATION
# ==========================================================

elif selected_task == tasks[14]:

    st.header("High-volume and long-duration categories")

    query = filtered_query("""
        WITH category_volume AS (
            SELECT
                complaint_type,
                COUNT(*) AS total_requests
            FROM public.service_requests
            WHERE {where}
              AND complaint_type IS NOT NULL
            GROUP BY complaint_type
        ),

        category_resolution AS (
            SELECT
                complaint_type,
                PERCENTILE_CONT(0.5)
                    WITHIN GROUP (ORDER BY resolution_hours)
                    AS median_resolution_hours
            FROM public.service_requests
            WHERE {where}
              AND complaint_type IS NOT NULL
              AND resolution_hours IS NOT NULL
              AND resolution_hours >= 0
            GROUP BY complaint_type
        ),

        overall_stats AS (
            SELECT
                (SELECT AVG(total_requests)
                 FROM category_volume) AS average_volume,

                (SELECT PERCENTILE_CONT(0.5)
                 WITHIN GROUP (ORDER BY resolution_hours)
                 FROM public.service_requests
                 WHERE {where}
                   AND resolution_hours IS NOT NULL
                   AND resolution_hours >= 0
                ) AS overall_median
        )

        SELECT
            cv.complaint_type,
            cv.total_requests,
            ROUND(cr.median_resolution_hours::numeric, 2)
                AS median_resolution_hours
        FROM category_volume cv
        JOIN category_resolution cr
            ON cv.complaint_type = cr.complaint_type
        CROSS JOIN overall_stats os
        WHERE cv.total_requests > os.average_volume
          AND cr.median_resolution_hours > os.overall_median
        ORDER BY cv.total_requests DESC;
    """)

    result = run_sql(query, params)

    if result is not None and not result.empty:

        show_results(result)

        chart_data = result.sort_values(
            "median_resolution_hours",
            ascending=True
        )

        fig = px.bar(
            chart_data,
            x="median_resolution_hours",
            y="complaint_type",
            orientation="h",
            title="High Volume and Long Duration Complaint Categories",
            labels={
                "complaint_type": "Complaint Category",
                "median_resolution_hours": "Median Resolution (Hours)"
            },
            hover_data=["total_requests"]
        )

        show_chart(fig)

        show_insight(
            f"The analysis identified {len(result)} complaint categories "
            "with both above-average request volume and above-median "
            "resolution time. These categories may need closer attention "
            "because they receive many requests and take longer to resolve."
        )

    else:
        st.info(
            "No complaint categories meet both conditions for the selected filters."
        )


# ==========================================================
# FOOTER
# ==========================================================

if pending_result is not None:
    st.subheader("Data / Results")
    st.dataframe(pending_result, use_container_width=True, hide_index=True)
    pending_result = None

st.divider()

st.caption(
    "Urban Pulse | NYC 311 Analytics | "
    "Exploratory analysis based on recorded service requests."
)
