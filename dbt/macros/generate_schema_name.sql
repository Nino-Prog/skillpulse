{# Use the folder schema as-is (skills_staging, skills_marts), with an optional prefix for CI/test runs. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ var('schema_prefix', '') ~ (custom_schema_name if custom_schema_name else target.schema) }}
{%- endmacro %}
