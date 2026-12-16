select id, country_id, email from {{ ref('stg_customers') }}
