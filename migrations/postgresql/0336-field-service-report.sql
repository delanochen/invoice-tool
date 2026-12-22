alter table field_repairs
    add column if not exists service_report_data text not null default '';
