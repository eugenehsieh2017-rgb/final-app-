$env:GEO_EXPERT_ALLOW_SATELLITE_FETCH="1"
$env:GEO_EXPERT_SATELLITE_PROVIDER="gee"
$env:GEO_EXPERT_GEE_ENABLED="1"

py -3.13 -X utf8 -c "from plugins.geo_expert.tools import pack_run_handler; print(pack_run_handler({'pack_id': 'real_estate_insight', 'user_request':'分析這個基地周邊環境', 'mode': 'production', 'inputs':{'aoi': {'west':120.7, 'south':23.45, 'east': 120.72, 'north': 23.47}}}))"
