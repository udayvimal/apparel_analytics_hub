from airflow import DAG
from airflow.operators.python import PythonOperator
from datetime import datetime, timedelta
from etl import ensure_campaigns, fetch_fx, fetch_commodities, compute_advanced_kpis

default_args = {
    "owner": "uday",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}

def log_task_start(task_name):
    print(f"[DEBUG] Starting task: {task_name}")

def log_task_end(task_name):
    print(f"[DEBUG] Finished task: {task_name}")

with DAG(
    dag_id="etl_pipeline",
    default_args=default_args,
    description="ETL pipeline with PostgreSQL",
    schedule_interval="@daily",
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["etl", "postgresql"],
) as dag:

    task_campaigns = PythonOperator(
        task_id="ensure_campaigns",
        python_callable=lambda: (log_task_start("ensure_campaigns"), ensure_campaigns(), log_task_end("ensure_campaigns")),
    )

    task_fx = PythonOperator(
        task_id="fetch_fx",
        python_callable=lambda: (log_task_start("fetch_fx"), fetch_fx(), log_task_end("fetch_fx")),
    )

    task_commodities = PythonOperator(
        task_id="fetch_commodities",
        python_callable=lambda: (log_task_start("fetch_commodities"), fetch_commodities(), log_task_end("fetch_commodities")),
    )

    task_kpis = PythonOperator(
        task_id="compute_advanced_kpis",
        python_callable=lambda: (log_task_start("compute_advanced_kpis"), compute_advanced_kpis(), log_task_end("compute_advanced_kpis")),
    )

    # Run first three in parallel, then KPIs
    [task_campaigns, task_fx, task_commodities] >> task_kpis
