import sys
sys.path.insert(0, 'D:/畢業專題實作/final 0527/final')
import traceback
try:
    from web_ui.analysis.spatial_llm_controller import overlay_with_cadastral_postgis
    print("SUCCESS")
except Exception as e:
    print("ERROR:", repr(e))
    traceback.print_exc()
