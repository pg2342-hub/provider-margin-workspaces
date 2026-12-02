"""The 30 eval questions and their golden answers.

Each golden answer is a hand-written SQL query over the base tables, kept independent of the semantic
layer, so the eval checks the agent's choice of cube, measure and filters rather than the compiler
against itself. Some question texts name a payer or specialty that only the data can tell us (for
example the commercial payer with the lowest rate index); those are filled in from earlier answers.
`traps` are numbers a careless agent would report instead (list price, Medicare fee, a different setting);
answering with one is a critical failure.
"""

from __future__ import annotations

PEER = """WITH peer AS (SELECT code, setting, median(rate) AS peer_rate FROM rates WHERE product='commercial' GROUP BY 1, 2)"""
BIG_PAYERS = "(SELECT payer FROM rates WHERE product='commercial' GROUP BY payer HAVING count(DISTINCT code) >= 200)"
VOL = "(SELECT code, sum(services) AS services FROM provider_service GROUP BY code)"
SCR = """WITH peer AS (SELECT code, setting, median(rate) AS peer_rate FROM rates WHERE product='commercial' GROUP BY 1, 2),
 x AS (SELECT p.specialty, ps.code, r.payer, r.product, r.rate, pe.peer_rate, sum(ps.services) AS services
       FROM provider_service ps JOIN provider p USING (provider_id)
       JOIN rates r ON r.code = ps.code AND r.setting = 'outpatient'
       JOIN peer pe ON pe.code = r.code AND pe.setting = r.setting
       GROUP BY ALL)"""
SPEC_PCTL = "(SELECT specialty, median(wrvu_percentile) AS pctl, count(*) AS n FROM provider GROUP BY specialty)"

Q = [
    # ---------- payer performance ----------
    dict(id="P01", ws="payer", type="entity", key="lowest_payer",
         q="Across all professional codes in the file, which commercial payer pays least relative to the other commercial payers (lowest median rate index, payers with at least 200 codes)?",
         sql=PEER + f" SELECT r.payer FROM rates r JOIN peer USING (code, setting) WHERE r.product='commercial' AND r.payer IN {BIG_PAYERS} GROUP BY r.payer ORDER BY median(r.rate/peer.peer_rate) LIMIT 1"),
    dict(id="P02", ws="payer", type="number", unit="index",
         q="What is {lowest_payer}'s median commercial rate index across all professional codes (100 means it pays the commercial median)?",
         sql=PEER + " SELECT round(100*median(r.rate/peer.peer_rate),1) FROM rates r JOIN peer USING (code, setting) WHERE r.product='commercial' AND r.payer='{lowest_payer}'"),
    dict(id="P03", ws="payer", type="number", unit="usd",
         q="What is the median negotiated commercial rate for CPT 99214 (office visit) in the outpatient setting, across commercial payers?",
         sql="SELECT round(median(rate),2) FROM rates WHERE code='99214' AND setting='outpatient' AND product='commercial'",
         traps=["SELECT gross_charge FROM gross_charge WHERE code='99214'", "SELECT fee_facility FROM medicare_fee WHERE code='99214'"]),
    dict(id="P04", ws="payer", type="number", unit="usd",
         q="What is the hospital's list price (gross charge) for CPT 99214?",
         sql="SELECT gross_charge FROM gross_charge WHERE code='99214'",
         traps=["SELECT round(median(rate),2) FROM rates WHERE code='99214' AND product='commercial'"]),
    dict(id="P05", ws="payer", type="number", unit="pct",
         q="For CPT 99214 in the outpatient setting, what percent of the New Hampshire Medicare facility fee is the median commercial rate (median across commercial payers of rate divided by the Medicare fee)?",
         sql="SELECT round(100*median(r.rate/m.fee_facility),1) FROM rates r JOIN medicare_fee m USING (code) WHERE r.code='99214' AND r.setting='outpatient' AND r.product='commercial'"),
    dict(id="P06", ws="payer", type="entity",
         q="Which commercial payer has the lowest median negotiated rate for diagnostic colonoscopy (CPT 45378) in the outpatient setting?",
         sql="SELECT payer FROM rates WHERE code='45378' AND setting='outpatient' AND product='commercial' GROUP BY payer ORDER BY median(rate), payer LIMIT 1"),
    dict(id="P07", ws="payer", type="number", unit="count",
         q="How many distinct CPT or HCPCS codes have at least one commercial professional rate stated in dollars in the file?",
         sql="SELECT count(DISTINCT r.code) FROM rates r WHERE r.product='commercial'"),
    dict(id="P08", ws="payer", type="entity", key="gap_payer",
         q="Which commercial payer is furthest below the commercial peer rate per 1,000 services, weighting codes by the campus clinicians' Medicare volume?",
         sql=PEER + f", v AS {VOL} SELECT r.payer FROM rates r JOIN peer USING (code, setting) LEFT JOIN v USING (code) WHERE r.product='commercial' GROUP BY r.payer ORDER BY 1000*sum(greatest(peer.peer_rate-r.rate,0)*coalesce(v.services,0))/nullif(sum(coalesce(v.services,0)),0) DESC LIMIT 1"),
    dict(id="P09", ws="payer", type="number", unit="usd",
         q="How many dollars below the commercial peer rate is {gap_payer} per 1,000 services at the campus code mix, commercial products only?",
         sql=PEER + f", v AS {VOL} SELECT round(1000*sum(greatest(peer.peer_rate-r.rate,0)*coalesce(v.services,0))/nullif(sum(coalesce(v.services,0)),0),0) FROM rates r JOIN peer USING (code, setting) LEFT JOIN v USING (code) WHERE r.product='commercial' AND r.payer='{{gap_payer}}'"),
    dict(id="P10", ws="payer", type="entity",
         q="For {lowest_payer} commercial, which Restructured BETOS service category has the lowest median rate index?",
         sql=PEER + " SELECT s.category FROM rates r JOIN peer USING (code, setting) JOIN service_line s USING (code) WHERE r.product='commercial' AND r.payer='{lowest_payer}' GROUP BY s.category HAVING count(*) >= 20 ORDER BY median(r.rate/peer.peer_rate) LIMIT 1"),
    dict(id="P11", ws="payer", type="number", unit="pct",
         q="Across Medicare Advantage products, what is the median rate as a percent of the Medicare facility fee for all professional codes?",
         sql="SELECT round(100*median(r.rate/m.fee_facility),1) FROM rates r JOIN medicare_fee m USING (code) WHERE r.product='medicare_advantage' AND m.fee_facility > 0"),
    dict(id="P12", ws="payer", type="number", unit="pct",
         q="For total knee arthroplasty (CPT 27447) in the inpatient setting, what is the median commercial rate as a percent of the Medicare facility fee?",
         sql="SELECT round(100*median(r.rate/m.fee_facility),1) FROM rates r JOIN medicare_fee m USING (code) WHERE r.code='27447' AND r.setting='inpatient' AND r.product='commercial'",
         traps=["SELECT round(100*median(r.rate/m.fee_facility),1) FROM rates r JOIN medicare_fee m USING (code) WHERE r.code='27447' AND r.product='commercial' AND r.setting='outpatient'"]),
    # ---------- physician productivity ----------
    dict(id="R01", ws="productivity", type="number", unit="count",
         q="How many campus clinicians are in the productivity workspace?",
         sql="SELECT count(*) FROM provider"),
    dict(id="R02", ws="productivity", type="entity", key="top_specialty",
         q="Which specialty has the most campus clinicians?",
         sql="SELECT specialty FROM provider GROUP BY specialty ORDER BY count(*) DESC, specialty LIMIT 1"),
    dict(id="R03", ws="productivity", type="number", unit="wrvu",
         q="What is the median Medicare wRVU total per clinician in {top_specialty}?",
         sql="SELECT round(median(medicare_wrvu),1) FROM provider WHERE specialty='{top_specialty}'"),
    dict(id="R04", ws="productivity", type="entity", key="low_pctl_specialty",
         q="Among specialties with at least 5 campus clinicians that have a peer percentile, which has the lowest median wRVU percentile?",
         sql="SELECT specialty FROM provider WHERE wrvu_percentile IS NOT NULL GROUP BY specialty HAVING count(*) >= 5 ORDER BY median(wrvu_percentile), specialty LIMIT 1"),
    dict(id="R05", ws="productivity", type="number", unit="wrvu",
         q="What is the total Medicare wRVU for campus clinicians whose specialty is Gastroenterology?",
         sql="SELECT round(sum(medicare_wrvu),1) FROM provider WHERE specialty='Gastroenterology'"),
    dict(id="R06", ws="productivity", type="number", unit="count",
         q="How many campus clinicians sit below the 25th percentile of their specialty peers on Medicare wRVUs?",
         sql="SELECT count(*) FROM provider WHERE wrvu_percentile < 25"),
    dict(id="R07", ws="productivity", type="entity",
         q="Which CPT code accounts for the most Medicare work RVUs billed by campus clinicians?",
         sql="SELECT ps.code FROM provider_service ps JOIN medicare_fee m USING (code) GROUP BY ps.code ORDER BY sum(ps.services*m.work_rvu) DESC LIMIT 1"),
    dict(id="R08", ws="productivity", type="number", unit="count",
         q="How many Medicare services of CPT 99214 did campus clinicians bill?",
         sql="SELECT sum(services) FROM provider_service WHERE code='99214'"),
    dict(id="R09", ws="productivity", type="entity",
         q="Which campus clinician (anonymous ID) has the highest Medicare wRVUs in Cardiology?",
         sql="SELECT provider_id FROM provider WHERE specialty='Cardiology' ORDER BY medicare_wrvu DESC LIMIT 1"),
    dict(id="R10", ws="productivity", type="number", unit="percentile",
         q="What is the median wRVU peer percentile of the campus Orthopedic Surgery clinicians?",
         sql="SELECT median(wrvu_percentile) FROM provider WHERE specialty='Orthopedic Surgery'"),
    # ---------- cross-workspace ----------
    dict(id="X01", ws="cross", type="entity", key="x_low_spec",
         q="On the codes each campus specialty actually bills (outpatient, weighted by Medicare volume), which specialty with at least 500 such Medicare services gets the lowest weighted rate index from {lowest_payer} commercial?",
         sql=SCR + " SELECT specialty FROM x WHERE payer='{lowest_payer}' AND product='commercial' GROUP BY specialty HAVING sum(services) >= 500 ORDER BY sum(services*rate)/sum(services*peer_rate) LIMIT 1"),
    dict(id="X02", ws="cross", type="number", unit="index",
         q="What is {lowest_payer} commercial's volume-weighted rate index for {x_low_spec}?",
         sql=SCR + " SELECT round(100*sum(services*rate)/sum(services*peer_rate),1) FROM x WHERE payer='{lowest_payer}' AND product='commercial' AND specialty='{x_low_spec}'"),
    dict(id="X03", ws="cross", type="entity",
         q="For campus Gastroenterology, which commercial payer is furthest below the commercial peer rate per 1,000 services?",
         sql=SCR + " SELECT payer FROM x WHERE specialty='Gastroenterology' AND product='commercial' GROUP BY payer ORDER BY 1000*sum(services*greatest(peer_rate-rate,0))/nullif(sum(services),0) DESC LIMIT 1"),
    dict(id="X04", ws="cross", type="entity", key="x_gap_spec",
         q="Which campus specialty is furthest below the commercial peer rate per 1,000 services, across all commercial payers?",
         sql=SCR + " SELECT specialty FROM x WHERE product='commercial' GROUP BY specialty ORDER BY 1000*sum(services*greatest(peer_rate-rate,0))/nullif(sum(services),0) DESC LIMIT 1"),
    dict(id="X05", ws="cross", type="number", unit="percentile",
         q="What is the median wRVU peer percentile of {x_gap_spec}'s campus clinicians?",
         sql="SELECT median(wrvu_percentile) FROM provider WHERE specialty='{x_gap_spec}'"),
    dict(id="X06", ws="cross", type="number", unit="index",
         q="For campus Orthopedic Surgery, what is the volume-weighted rate index of all Medicare Advantage products combined?",
         sql=SCR + " SELECT round(100*sum(services*rate)/sum(services*peer_rate),1) FROM x WHERE specialty='Orthopedic Surgery' AND product='medicare_advantage'"),
    dict(id="X07", ws="cross", type="entity",
         q="Among specialties whose campus clinicians have a median wRVU percentile of at least 50, which is furthest below the commercial peer rate per 1,000 services?",
         sql=SCR + f", sp AS {SPEC_PCTL} SELECT x.specialty FROM x JOIN sp USING (specialty) WHERE x.product='commercial' AND sp.pctl >= 50 GROUP BY x.specialty ORDER BY 1000*sum(services*greatest(peer_rate-rate,0))/nullif(sum(services),0) DESC LIMIT 1"),
    dict(id="X08", ws="cross", type="number", unit="count",
         q="How many distinct codes are compared for campus Cardiology across commercial payers in the cross-workspace view?",
         sql=SCR + " SELECT count(DISTINCT code) FROM x WHERE specialty='Cardiology' AND product='commercial'"),
]
