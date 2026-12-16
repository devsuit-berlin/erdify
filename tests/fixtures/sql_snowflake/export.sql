create or replace database ERDIFY_FIXTURE;

create or replace schema ERDIFY_FIXTURE.CORE;

create or replace TABLE ERDIFY_FIXTURE.CORE.CUSTOMER (
    ID NUMBER(38,0) NOT NULL autoincrement start 1 increment 1 noorder,
    EMAIL VARCHAR(255) NOT NULL,
    "displayName" VARCHAR(16777216),
    ATTRS VARIANT,
    CREATED_AT TIMESTAMP_NTZ(9) DEFAULT CURRENT_TIMESTAMP(),
    unique (EMAIL),
    primary key (ID)
)COMMENT='customers'
;
create or replace dynamic table ERDIFY_FIXTURE.CORE.CUSTOMER_TOTALS(
    CUSTOMER_ID,
    TOTAL
) target_lag = '1 day' refresh_mode = AUTO initialize = ON_CREATE warehouse = COMPUTE_WH
 as select CUSTOMER_ID, sum(TOTAL) as TOTAL from ORDERS group by CUSTOMER_ID;
create or replace TRANSIENT TABLE ERDIFY_FIXTURE.CORE.ORDERS cluster by (CUSTOMER_ID)(
    ID NUMBER(38,0) NOT NULL,
    CUSTOMER_ID NUMBER(38,0) NOT NULL,
    TOTAL NUMBER(10,2),
    primary key (ID),
    constraint FK_ORDERS_CUSTOMER foreign key (CUSTOMER_ID) references ERDIFY_FIXTURE.CORE.CUSTOMER(ID)
);
create or replace TABLE ERDIFY_FIXTURE.CORE.ORDER_ITEM (
    ORDER_ID NUMBER(38,0) NOT NULL,
    SKU VARCHAR(40) NOT NULL,
    QTY NUMBER(5,0) DEFAULT 1 COMMENT 'units',
    constraint PK_ORDER_ITEM primary key (ORDER_ID, SKU),
    constraint FK_ITEM_ORDER foreign key (ORDER_ID) references ERDIFY_FIXTURE.CORE.ORDERS(ID),
    constraint FK_ITEM_PRODUCT foreign key (SKU) references ERDIFY_FIXTURE.CORE.PRODUCT(SKU)
);
create or replace TABLE ERDIFY_FIXTURE.CORE.PRODUCT (
    SKU VARCHAR(40) NOT NULL,
    TAGS ARRAY,
    META OBJECT,
    ORIGIN GEOGRAPHY,
    SEEN_LTZ TIMESTAMP_LTZ(9),
    SEEN_TZ TIMESTAMP_TZ(9),
    primary key (SKU)
);
create or replace view ERDIFY_FIXTURE.CORE.BIG_ORDERS(
    ID,
    TOTAL
) as select ID, TOTAL from ORDERS where TOTAL > 100;
create or replace schema ERDIFY_FIXTURE.PUBLIC;
