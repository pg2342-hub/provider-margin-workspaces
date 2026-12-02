from __future__ import annotations

import duckdb
import pytest


@pytest.fixture(scope="session")
def clean(tmp_path_factory):
    """A tiny, invented copy of every clean table, so tests never depend on the real downloads."""
    d = tmp_path_factory.mktemp("clean")
    con = duckdb.connect()
    con.execute("""CREATE TABLE rates AS SELECT * FROM (VALUES
        ('99213','outpatient','Aetna','commercial',2,100.0,95.0,105.0,'fee schedule'),
        ('99213','outpatient','Anthem','commercial',3,140.0,140.0,140.0,'fee schedule'),
        ('99213','outpatient','Cigna','commercial',1,120.0,120.0,120.0,'fee schedule'),
        ('99213','outpatient','Anthem','medicare_advantage',1,92.0,92.0,92.0,'fee schedule'),
        ('45378','outpatient','Aetna','commercial',1,300.0,300.0,300.0,'fee schedule'),
        ('45378','outpatient','Anthem','commercial',1,500.0,500.0,500.0,'fee schedule'),
        ('45378','outpatient','Cigna','commercial',1,400.0,400.0,400.0,'fee schedule'),
        ('27447','inpatient','Aetna','commercial',1,2000.0,2000.0,2000.0,'fee schedule'),
        ('27447','inpatient','Anthem','commercial',1,1600.0,1600.0,1600.0,'fee schedule')
        ) t(code, setting, payer, product, n_plans, rate, rate_min, rate_max, methodology)""")
    con.execute("""CREATE TABLE medicare_fee AS SELECT * FROM (VALUES
        ('99213','Office o/p est low 20 min','A',1.3,95.0,70.0),
        ('45378','Diagnostic colonoscopy','A',3.26,380.0,200.0),
        ('27447','Total knee arthroplasty','A',19.43,1300.0,1300.0)
        ) t(code, description, status, work_rvu, fee_nonfacility, fee_facility)""")
    con.execute("""CREATE TABLE service_line AS SELECT * FROM (VALUES
        ('99213','Evaluation and Management','Office/Outpatient Services','Office visit'),
        ('45378','Procedures','Gastrointestinal','Colonoscopy'),
        ('27447','Procedures','Musculoskeletal','Joint replacement')
        ) t(code, category, subcategory, family)""")
    con.execute("CREATE TABLE gross_charge AS SELECT * FROM (VALUES ('99213',310.0),('45378',1900.0),('27447',9000.0)) t(code, gross_charge)")
    con.execute("""CREATE TABLE provider AS SELECT * FROM (VALUES
        ('C-0001','k1','Gastroenterology',3000.0,900.0,400.0,40,80.0),
        ('C-0002','k2','Gastroenterology',1200.0,500.0,200.0,40,20.0),
        ('C-0003','k3','Orthopedic Surgery',5000.0,700.0,300.0,25,60.0)
        ) t(provider_id, provider_key, specialty, medicare_wrvu, services, beneficiaries, peer_n, wrvu_percentile)""")
    con.execute("""CREATE TABLE provider_service AS SELECT * FROM (VALUES
        ('C-0001','45378','F',500.0,450.0,210.0),
        ('C-0001','99213','O',400.0,300.0,70.0),
        ('C-0002','45378','F',200.0,190.0,210.0),
        ('C-0003','27447','F',100.0,100.0,1300.0),
        ('C-0003','99213','O',600.0,400.0,70.0)
        ) t(provider_id, code, place, services, beneficiaries, medicare_allowed_avg)""")
    con.execute("CREATE TABLE peer_provider AS SELECT * FROM (VALUES ('p1','Gastroenterology','VT',2000.0,700.0)) t(provider_key, specialty, state, medicare_wrvu, services)")
    for t in ["rates", "medicare_fee", "service_line", "gross_charge", "provider", "provider_service", "peer_provider"]:
        con.execute(f"COPY {t} TO '{d / (t + '.parquet')}' (FORMAT parquet)")
    return d


@pytest.fixture()
def con(clean):
    from pmw.semantic import connect
    return connect(clean)
