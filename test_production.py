import os
import json

# Force environment variables for satellite fetch
os.environ["GEO_EXPERT_ALLOW_SATELLITE_FETCH"] = "1"
os.environ["GEO_EXPERT_SATELLITE_PROVIDER"] = "gee"
os.environ["GEO_EXPERT_GEE_ENABLED"] = "1"
os.environ["GEE_ALLOW_REAL_NETWORK"] = "true"

from plugins.geo_expert.tools import pack_run_handler

payload = {
    'pack_id': 'real_estate_insight',
    'user_request': '分析這個基地周邊環境',
    'mode': 'production',
    'inputs': {
        'aoi': {
            'west': 120.7,
            'south': 23.45,
            'east': 120.72,
            'north': 23.47
        }
    }
}

result = pack_run_handler(payload)
print(result)
