"""
SkillPulse daily DAG: runs after JobPulse's morning snapshot (07:15 New York) on the same Airflow.
extract (new postings' full text) -> tag (rule-based skills) -> dbt build (models + tests) -> dashboard -> publish.
The LLM evaluation is a separate weekly sample (it uses a rate-limited free API), not part of the daily path.
"""
import datetime as dt
import os

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

HOME = os.path.expanduser("~/apps/skillpulse")
PY = os.path.expanduser("~/apps/jobpulse/.venv/bin/python")
DBT = os.path.expanduser("~/apps/jobpulse/.dbt-venv/bin/dbt")

with DAG(
    dag_id="skillpulse_daily",
    schedule="45 7 * * *",
    start_date=dt.datetime(2026, 12, 4),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": dt.timedelta(minutes=10)},
    tags=["skillpulse", "portfolio"],
) as dag:
    extract = BashOperator(task_id="extract", bash_command=f"cd {HOME} && {PY} -m skillpulse.extract")
    tag = BashOperator(task_id="tag", bash_command=f"cd {HOME} && {PY} -m skillpulse.tag")
    dbt_build = BashOperator(task_id="dbt_build", bash_command=f"cd {HOME}/dbt && {DBT} build --profiles-dir .")
    dashboard = BashOperator(task_id="dashboard", bash_command=f"cd {HOME} && {PY} -m dashboard.build")
    publish = BashOperator(task_id="publish", bash_command=f"bash {HOME}/publish.sh")
    extract >> tag >> dbt_build >> dashboard >> publish
