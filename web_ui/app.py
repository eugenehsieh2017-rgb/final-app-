import streamlit as st
import sys
import os
import time
import logging
from pathlib import Path

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("chromadb").setLevel(logging.WARNING)

# ---------------------------------------------------------------------------
# Setup paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.append(str(PROJECT_ROOT))


import folium
from streamlit_folium import st_folium
from folium.plugins import Draw
st.set_page_config(
    page_title="Geo-Orchestrator 空間智慧平台",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ---------------------------------------------------------------------------
# Hero Header
# ---------------------------------------------------------------------------
st.title('🌍 Geo-Orchestrator')
st.caption('智慧型都市計畫與土地管理平台 &nbsp;·&nbsp; AI Agent &nbsp;·&nbsp; 衛星影像分析 &nbsp;·&nbsp; PostGIS 空間運算 &nbsp;·&nbsp; 法規 RAG')
st.markdown('---')

# ---------------------------------------------------------------------------
# Cached resources — avoid re-init on every interaction
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def _get_db_engine():
    from database.init_postgis import get_engine
    return get_engine()

@st.cache_resource(show_spinner=False)
def _get_rag_search():
    try:
        from analysis.rag_tools import search_regulations
        return search_regulations, True
    except Exception as e:
        return None, False

_rag_fn, RAG_READY = _get_rag_search()
def search_regulations(query, source_filter=None, top_k=5):
    if _rag_fn:
        return _rag_fn(query, source_filter=source_filter, top_k=top_k)
    return {"status": "error", "error": "RAG module not loaded"}

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Probe services (快取 30 秒，讓地圖 pan rerun 時不重跟資料庫)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=30, show_spinner=False)
def _probe_postgis():
    try:
        import pandas as pd
        e = _get_db_engine()
        cnt = pd.read_sql("SELECT COUNT(*) AS n FROM cadastral_parcels;", e).iloc[0]['n']
        return True, int(cnt)
    except:
        return False, 0

@st.cache_data(ttl=30, show_spinner=False)
def _probe_chroma():
    try:
        import chromadb
        from chromadb.config import Settings
        cc = chromadb.HttpClient(
            host=os.getenv("CHROMA_HOST","localhost"),
            port=int(os.getenv("CHROMA_PORT","8000")),
            settings=Settings(anonymized_telemetry=False)
        )
        cc.heartbeat()
        col = cc.get_or_create_collection(os.getenv("CHROMA_COLLECTION_REGULATIONS","urban_regulations"))
        return True, col.count()
    except:
        return False, 0

@st.cache_data(ttl=30, show_spinner=False)
def _probe_lm():
    try:
        import urllib.request
        urllib.request.urlopen("http://localhost:1234/v1/models", timeout=1)
        return True
    except:
        return False

_pg_ok, _pg_cnt   = _probe_postgis()
_ch_ok, _ch_cnt   = _probe_chroma()
_lm_ok            = _probe_lm()

# ---------------------------------------------------------------------------
# Sidebar — Microservice Metrics + Expander Settings
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        '<p style="font-size:.68rem;letter-spacing:.1em;text-transform:uppercase;'
        'color:#475569;margin:0 0 10px 0">MICROSERVICES STATUS</p>',
        unsafe_allow_html=True
    )

    st.markdown("---")
    # PostGIS
    if _pg_ok:
        st.markdown(f"🗄️ **PostGIS**<br><span style='color:green'>●</span> Online | {_pg_cnt:,} records", unsafe_allow_html=True)
    else:
        st.markdown("🗄️ **PostGIS**<br><span style='color:red'>●</span> Offline | ⚠️ 請啟動 Docker 容器", unsafe_allow_html=True)
        
    st.markdown("<br>", unsafe_allow_html=True)

    # ChromaDB
    if _ch_ok:
        st.markdown(f"🧲 **ChromaDB**<br><span style='color:green'>●</span> Online | {_ch_cnt:,} chunks", unsafe_allow_html=True)
    else:
        st.markdown("🧲 **ChromaDB**<br><span style='color:red'>●</span> Offline | ⚠️ 請啟動 Docker 容器", unsafe_allow_html=True)
        
    st.markdown("<br>", unsafe_allow_html=True)

    # LM Studio
    if _lm_ok:
        st.markdown("🤖 **LM Studio**<br><span style='color:green'>●</span> Online | localhost:1234", unsafe_allow_html=True)
    else:
        st.markdown("🤖 **LM Studio**<br><span style='color:red'>●</span> Offline | 💡 AI 對話功能暫不可用", unsafe_allow_html=True)

    st.markdown("---")

    with st.expander("⚙️ 進階檢索設定", expanded=False):
        top_k = st.slider("回傳筆數 (Top K)", min_value=1, max_value=10, value=5)
        source_filter = st.text_input(
            "來源過濾",
            value="",
            placeholder="例：國土計畫法（可留空）"
        )

    st.markdown(
        '<p style="font-size:.65rem;color:#1e293b;text-align:center;margin-top:12px">'
        'PostGIS · ChromaDB · openEO · LM Studio · bge-m3</p>',
        unsafe_allow_html=True
    )

# ── Tab 異常隔離與安全保護裝飾器 ──
class TabGuard:
    def __init__(self, tab, name):
        self.tab = tab
        self.name = name
    def __enter__(self):
        self.tab.__enter__()
        return self
    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is not None:
                # 🛡️ 關鍵修正：切勿攔截 Streamlit 的內部控制流異常（例如 RerunException, StopException）
                # 否則會導致 st.rerun() 或 st.stop() 被誤判為一般錯誤而在頁面上被攔截
                exc_name = exc_type.__name__
                if exc_name in ["RerunException", "StopException"]:
                    return False  # 放行，不攔截，交給 Streamlit 核心引擎處理

                import traceback
                import streamlit as st
                st.error(f"❌ {self.name} 發生未預期的錯誤：{exc_val}")
                with st.expander("🔍 錯誤軌跡與偵錯詳情"):
                    st.code("".join(traceback.format_exception(exc_type, exc_val, exc_tb)))
                return True # 強制攔截錯誤，隔離防禦，不影響其他 Tab 的載入
        finally:
            self.tab.__exit__(exc_type, exc_val, exc_tb)

# ── Tab 4 GIS 資料庫快取存取優化 ──
@st.cache_data(show_spinner=False)
def _get_cached_layer_data(layer_name):
    import geopandas as gpd
    engine = _get_db_engine()
    safe_name = layer_name.replace("'", "''")
    q = (
        f"SELECT parcel_id, zone_type, area_m2, source_file,"
        f" ST_Simplify(geom, 0.0001) as geom"
        f" FROM cadastral_parcels"
        f" WHERE source_file = '{safe_name}' LIMIT 2000;"
    )
    gdf = gpd.read_postgis(q, engine, geom_col="geom")
    return gdf

@st.cache_data(show_spinner=False)
def _get_cached_layer_centroid(layer_name):
    import pandas as pd
    engine = _get_db_engine()
    safe_layer = layer_name.replace("'", "''")
    center_q = (
        f"SELECT ST_Y(ST_Centroid(ST_Collect(geom))) as lat,"
        f" ST_X(ST_Centroid(ST_Collect(geom))) as lon"
        f" FROM cadastral_parcels WHERE source_file = '{safe_layer}';"
    )
    cdf = pd.read_sql(center_q, engine)
    lat = float(cdf['lat'].iloc[0]) if not cdf.empty and pd.notna(cdf['lat'].iloc[0]) else 23.99
    lon = float(cdf['lon'].iloc[0]) if not cdf.empty and pd.notna(cdf['lon'].iloc[0]) else 120.55
    return lat, lon


# ---------------------------------------------------------------------------
# 主畫面：雙欄位佈局 (70% 主控台 / 30% AI 助手)
# ---------------------------------------------------------------------------

# 側邊欄：整合舊有的「系統資料中心」
with st.sidebar:
    st.markdown("---")
    with st.expander("🗂️ 系統資料中心 (上傳圖資)", expanded=False):
        st.header("🗺️ 空間圖資上傳與匯出 (PostGIS)")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("📥 圖資匯入")
            st.markdown("支援 `.geojson`, `.zip` (包含 SHP), `.kml`。您也可以同時上傳 `.qml` 樣式檔！")
            
            uploaded_file = st.file_uploader("1. 選擇空間資料檔 (GeoJSON/SHP ZIP/KML/7z)", type=['geojson', 'json', 'zip', 'kml', '7z'])
            uploaded_qml = st.file_uploader("2. 選擇 QML 樣式檔 (選填)", type=['qml'])
            target_layer = st.selectbox("3. 選擇匯入目標資料表", ["cadastral_parcels", "slopeland_conservation", "river_zones"], index=0)
            
            if uploaded_file is not None:
                if st.button("🚀 開始匯入圖資", type="primary"):
                    with st.spinner("正在解析圖形並匯入至 PostGIS..."):
                        try:
                            import tempfile
                            import shutil
                            from database.init_postgis import import_geojson, get_engine
                            
                            # Save QML if provided
                            if uploaded_qml is not None:
                                os.makedirs(os.path.join("data", "styles"), exist_ok=True)
                                qml_path = os.path.join("data", "styles", "cadastral_parcels.qml")
                                with open(qml_path, "wb") as f:
                                    f.write(uploaded_qml.getvalue())
                                st.success("🎨 QML 樣式檔已儲存！未來的 SHP 匯出將自動包含此樣式。")
                            
                            ext = os.path.splitext(uploaded_file.name)[1].lower()
                            with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
                                tmp.write(uploaded_file.getvalue())
                                tmp_path = tmp.name
                            
                            engine = get_engine()
                            extract_dir = None
                            total_rows_inserted = 0
                            imported_files = []
                            
                            if ext in ['.zip', '.7z']:
                                import glob
                                extract_dir = tempfile.mkdtemp()
                                
                                if ext == '.7z':
                                    import py7zr
                                    with py7zr.SevenZipFile(tmp_path, mode='r') as z:
                                        z.extractall(path=extract_dir)
                                else: # .zip
                                    import zipfile
                                    with zipfile.ZipFile(tmp_path, 'r') as z:
                                        z.extractall(path=extract_dir)
                                        
                                shp_files = glob.glob(os.path.join(extract_dir, '**', '*.shp'), recursive=True)
                                
                                if not shp_files:
                                    raise Exception(f"{ext} 壓縮檔內找不到任何 .shp 檔案！")
                                    
                                for shp_path in shp_files:
                                    original_name = f"{uploaded_file.name} -> {os.path.basename(shp_path)}"
                                    rows = import_geojson(
                                        filepath=shp_path,
                                        engine=engine,
                                        source=f"UI_Upload: {original_name}",
                                        original_filename=original_name,
                                        layer_name=target_layer
                                    )
                                    total_rows_inserted += rows
                                    imported_files.append(os.path.basename(shp_path))
                            else:
                                # .geojson, .json, .kml
                                total_rows_inserted = import_geojson(
                                    filepath=tmp_path,
                                    engine=engine,
                                    source=f"UI_Upload: {uploaded_file.name}",
                                    original_filename=uploaded_file.name,
                                    layer_name=target_layer
                                )
                                imported_files.append(uploaded_file.name)
                                
                            if len(imported_files) > 1:
                                st.success(f"✅ 匯入成功！共偵測到 {len(imported_files)} 個圖層，累計新增 {total_rows_inserted} 筆空間圖資物件。")
                                st.info("已匯入圖層：\n- " + "\n- ".join(imported_files))
                            else:
                                st.success(f"✅ 匯入成功！成功新增 {total_rows_inserted} 筆空間圖資物件。")
                            
                            try:
                                os.unlink(tmp_path)
                                if extract_dir:
                                    shutil.rmtree(extract_dir)
                            except:
                                pass
                            finally:
                                if 'engine' in locals():
                                    engine.dispose()
                        except Exception as e:
                            st.error(f"❌ 匯入失敗: {e}")
        
        with col2:
            st.subheader("📤 圖資匯出")
            st.markdown("將目前 PostGIS (`cadastral_parcels`) 資料庫內的圖資匯出。")
            
            try:
                from database.init_postgis import get_engine
                import pandas as pd
                engine = get_engine()
                sources_df = pd.read_sql("SELECT DISTINCT source_file FROM cadastral_parcels WHERE source_file IS NOT NULL;", engine)
                source_list = sources_df['source_file'].tolist() if not sources_df.empty else []
            except:
                source_list = []
                
            selected_source = st.selectbox("選擇要匯出的來源檔案", ["全部 (All)"] + source_list)
            custom_name = st.text_input("自訂匯出檔案名稱 (不含副檔名)", value="export_data")
            export_format = st.selectbox("選擇匯出格式", ["GeoJSON", "ESRI Shapefile (.zip)", "KML"])
            
            if st.button("📦 產生匯出檔案"):
                with st.spinner("正在從資料庫撈取並轉檔，請稍候..."):
                    try:
                        import geopandas as gpd
                        from database.init_postgis import get_engine
                        import tempfile
                        import shutil
                        import fiona
                        fiona.drvsupport.supported_drivers['KML'] = 'rw'
                        
                        engine = get_engine()
                        
                        if selected_source == "全部 (All)":
                            query = "SELECT parcel_id, zone_type, land_use, area_m2, source_file, geom FROM cadastral_parcels;"
                        else:
                            query = f"SELECT parcel_id, zone_type, land_use, area_m2, source_file, geom FROM cadastral_parcels WHERE source_file = '{selected_source}';"
                            
                        gdf = gpd.read_postgis(query, engine, geom_col="geom")
                        
                        if gdf.empty:
                            st.warning("查詢條件下沒有資料可匯出！")
                        else:
                            temp_dir = tempfile.mkdtemp()
                            base_name = custom_name.strip() or "export_data"
                            
                            if export_format == "GeoJSON":
                                out_path = os.path.join(temp_dir, f"{base_name}.geojson")
                                gdf.to_file(out_path, driver="GeoJSON")
                                mime = "application/geo+json"
                                file_name = f"{base_name}.geojson"
                                with open(out_path, "rb") as f:
                                    st.session_state['export_bytes'] = f.read()
                                    st.session_state['export_filename'] = file_name
                                    st.session_state['export_mime'] = mime
                                    
                            elif export_format == "KML":
                                out_path = os.path.join(temp_dir, f"{base_name}.kml")
                                gdf.to_file(out_path, driver="KML")
                                mime = "application/vnd.google-earth.kml+xml"
                                file_name = f"{base_name}.kml"
                                with open(out_path, "rb") as f:
                                    st.session_state['export_bytes'] = f.read()
                                    st.session_state['export_filename'] = file_name
                                    st.session_state['export_mime'] = mime
                                    
                            else:  # ESRI Shapefile (.zip)
                                shp_dir = os.path.join(temp_dir, "shapefile")
                                os.makedirs(shp_dir, exist_ok=True)
                                out_path = os.path.join(shp_dir, f"{base_name}.shp")
                                gdf.to_file(out_path, driver="ESRI Shapefile")
                                
                                # Bundle QML if it exists
                                qml_path = os.path.join("data", "styles", "cadastral_parcels.qml")
                                if os.path.exists(qml_path):
                                    shutil.copy(qml_path, os.path.join(shp_dir, f"{base_name}.qml"))
                                
                                zip_path = os.path.join(temp_dir, base_name)
                                shutil.make_archive(zip_path, 'zip', shp_dir)
                                
                                mime = "application/zip"
                                file_name = f"{base_name}.zip"
                                with open(f"{zip_path}.zip", "rb") as f:
                                    st.session_state['export_bytes'] = f.read()
                                    st.session_state['export_filename'] = file_name
                                    st.session_state['export_mime'] = mime
                            
                            st.success("✅ 轉檔完成！請點擊下方按鈕下載檔案。")
                    except Exception as e:
                        st.error(f"❌ 匯出失敗: {e}")
                        
            if 'export_bytes' in st.session_state:
                st.download_button(
                    label="📥 下載檔案",
                    data=st.session_state['export_bytes'],
                    file_name=st.session_state['export_filename'],
                    mime=st.session_state['export_mime']
                )


# 建立 7:3 雙欄位
col_main, col_ai = st.columns([7, 3])

# ==========================================
# 左側區塊：流程與視覺化主控台
# ==========================================
with col_main:
    st.markdown("### 🗺️ 互動式查緝地圖")

    # 最終穩定解法：
    # 1. 不快取 Map 物件 (會壞掉)，而是快取「資料庫查詢」讓建立地圖瞬間完成
    # 2. returned_objects=["last_active_drawing"] 確保平移不觸發 rerun
    # 3. 畫完圖形觸發 rerun 時，地圖中心會自動鎖定在剛剛畫的圖形上，不會縮放回台灣！
    import folium
    from streamlit_folium import st_folium
    from folium.plugins import Draw
    import geopandas as gpd
    from database.init_postgis import get_engine
    import json

    if "drawn_shapes" not in st.session_state:
        st.session_state.drawn_shapes = []

    # --- 快取資料庫查詢，讓地圖重繪時瞬間完成 ---
    @st.cache_data(ttl=300, show_spinner=False)
    def _get_postgis_layer_data():
        try:
            engine = get_engine()
            query = """
            SELECT parcel_id, COALESCE(source_file, '未知來源') as source_file, ST_Simplify(geom, 0.00005) as geom
            FROM cadastral_parcels
            WHERE ST_Intersects(geom, ST_MakeEnvelope(120.53, 23.97, 120.57, 24.01, 4326))
              AND (source_file LIKE '%%都計%%' OR source_file LIKE '%%非都%%')
            LIMIT 500;
            """
            gdf = gpd.read_postgis(query, engine, geom_col="geom")
            engine.dispose()
            return gdf
        except Exception as e:
            return None

    @st.cache_data(ttl=300, show_spinner=False)
    def _get_slopeland_data():
        try:
            engine = get_engine()
            query = """
            SELECT id, zone_type, ST_Simplify(geom, 0.00005) as geom
            FROM slopeland_conservation
            WHERE ST_Intersects(geom, ST_MakeEnvelope(120.53, 23.97, 120.57, 24.01, 4326))
            LIMIT 500;
            """
            gdf = gpd.read_postgis(query, engine, geom_col="geom")
            engine.dispose()
            return gdf
        except Exception as e:
            return None

    # 計算地圖預設中心點
    start_loc = [23.97, 120.98]
    start_zoom = 7

    # 如果有畫過圖形，自動將中心點設定在最後一個圖形上
    if st.session_state.drawn_shapes:
        last_shape = st.session_state.drawn_shapes[-1]
        geom = last_shape.get('geometry', {})
        coords = geom.get('coordinates', [])
        if geom.get('type') == 'Polygon' and coords:
            pts = coords[0]
            # 計算多邊形中心
            start_loc = [sum(c[1] for c in pts) / len(pts), sum(c[0] for c in pts) / len(pts)]
            start_zoom = 14

    m = folium.Map(location=start_loc, zoom_start=start_zoom, tiles='OpenStreetMap', name='🗺️ 開放街圖 (OSM)')

    # 衛星影像底圖
    folium.TileLayer(
        tiles='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        attr='Esri World Imagery',
        name='🛰️ 衛星影像 (Esri)',
        overlay=False,
        control=True
    ).add_to(m)

    # 把之前畫過的圖形加回地圖上，這樣就不會消失了
    for shape in st.session_state.drawn_shapes:
        folium.GeoJson(
            shape,
            style_function=lambda x: {'color': '#e74c3c', 'fillColor': '#e74c3c', 'fillOpacity': 0.25, 'weight': 2}
        ).add_to(m)

    draw = Draw(
        draw_options={'polyline': False, 'polygon': True, 'rectangle': True,
                      'circle': False, 'marker': False, 'circlemarker': False},
        edit_options={'edit': False}
    )
    draw.add_to(m)

    # 加入資料庫圖資
    gdf = _get_postgis_layer_data()
    if gdf is not None and not gdf.empty:
        fg_real_data = folium.FeatureGroup(name="🗺️ 資料庫圖資 (PostGIS)", show=True)
        folium.GeoJson(
            gdf.to_json(),
            style_function=lambda x: {'fillColor': '#3388ff', 'color': 'blue', 'weight': 1, 'fillOpacity': 0.1},
            tooltip=folium.GeoJsonTooltip(fields=['parcel_id', 'source_file'], aliases=['地籍編號:', '來源檔:'])
        ).add_to(fg_real_data)
        fg_real_data.add_to(m)

    # 加入山坡地保育區圖資
    gdf_slope = _get_slopeland_data()
    if gdf_slope is not None and not gdf_slope.empty:
        fg_slope_data = folium.FeatureGroup(name="⛰️ 山坡地保育區", show=True)
        folium.GeoJson(
            gdf_slope.to_json(),
            style_function=lambda x: {'fillColor': '#2ecc71', 'color': '#27ae60', 'weight': 2, 'fillOpacity': 0.3},
            tooltip=folium.GeoJsonTooltip(fields=['zone_type'], aliases=['分區類型:'])
        ).add_to(fg_slope_data)
        fg_slope_data.add_to(m)

    # 加入 YOLO 辨識結果 (若有)
    if st.session_state.get("yolo_results"):
        fg_yolo = folium.FeatureGroup(name="🚨 YOLO 疑似違建", show=True)
        folium.GeoJson(
            st.session_state.yolo_results,
            style_function=lambda x: {'fillColor': '#f1c40f', 'color': '#f39c12', 'weight': 3, 'fillOpacity': 0.6},
            tooltip=folium.GeoJsonTooltip(fields=['class_label', 'confidence'], aliases=['分類:', '信心度:'])
        ).add_to(fg_yolo)
        fg_yolo.add_to(m)

    folium.LayerControl(position='topright').add_to(m)

    # 只回傳畫圖結果，平移地圖絕不觸發 rerun
    map_data = st_folium(
        m,
        width="100%",
        height=500,
        returned_objects=["last_active_drawing"]
    )

    # 畫圖後自動捕獲 GeoJSON 並顯示
    if map_data and map_data.get('last_active_drawing'):
        drawn = map_data['last_active_drawing']
        # 避免重複加入
        if not any(d.get('geometry') == drawn.get('geometry') for d in st.session_state.drawn_shapes):
            st.session_state.drawn_shapes.append(drawn)
            st.rerun()  # 強制重新渲染把圖形畫上去

    if st.session_state.drawn_shapes:
        st.success(f"✅ 已捕獲 {len(st.session_state.drawn_shapes)} 個區域 — 複製下方 GeoJSON 貼入右側 AI 對話框：")
        for shape in st.session_state.drawn_shapes:
            st.code(json.dumps(shape['geometry'], indent=2), language="json")
        if st.button("🗑️ 清除畫布紀錄", key="clear_drawings"):
            st.session_state.drawn_shapes = []
            st.rerun()

# ==========================================
# 右側區塊：Hermes AI 對話與決策區
# ==========================================

    
    st.markdown("---")
    
    # 動態載入 Satellite Packs 做為情境選項
    import json
    from pathlib import Path
    packs_path = Path(__file__).resolve().parent.parent / "plugins" / "geo_expert" / "data" / "satellite_packs" / "packs.json"
    
    scenarios = ["無"]
    scenario_prompts = {}
    
    if packs_path.exists():
        try:
            with open(packs_path, "r", encoding="utf-8") as f:
                packs_data = json.load(f)
                for pack in packs_data.get("packs", []):
                    title = pack.get("title_zh", "")
                    if title:
                        scenarios.append(title)
                        scenario_prompts[title] = f"啟動【{title}】。請根據框選範圍，執行標準分析流程並產出報告。"
        except Exception as e:
            pass
            
    # 若檔案不存在的防呆機制
    if len(scenarios) == 1:
        scenarios.extend(["🚜 測試情境一：農地違章工廠盤查", "⛰️ 測試情境二：山坡地保育區開發"])
        scenario_prompts["🚜 測試情境一：農地違章工廠盤查"] = "請幫我盤點這塊區域（23.97, 120.98 附近）的農地違章工廠。"
        scenario_prompts["⛰️ 測試情境二：山坡地保育區開發"] = "請分析這個山坡地保育區（23.99, 120.55）是否有未經核准的開發。"
        
    scenario = st.selectbox("💡 快速切換應用情境 (載入自 Satellite Packs)", scenarios, index=0)
    
    st.info("🟢 系統就緒 | 等待輸入或框選")
    
    default_text = scenario_prompts.get(scenario, "")
    task_req = st.text_area("請輸入需求或指令：", value=default_text, placeholder="例如：請幫我盤點框選範圍內的疑似違章建築，並與合法建地資料庫比對。")
    start_btn = st.button("🚀 開始分析", type="primary")

    if start_btn:
        if task_req.strip() != "":
            st.session_state.hermes_msgs.append({"role": "user", "content": task_req})
            st.rerun()

with col_ai:
    st.markdown("### 🤖 Hermes 空間執法助理")
    chat_container = st.container(height=400)
    
    if "hermes_msgs" not in st.session_state:
        st.session_state.hermes_msgs = [
            {"role": "assistant", "content": "您好，我是 Hermes 空間執法助理，請在地圖上框選區域或輸入您的需求。"}
        ]
                
    # 使用 text_input 替代 chat_input 以支援雙欄位版面
    with st.form("chat_form", clear_on_submit=True):
        col_in, col_submit = st.columns([8, 2])
        with col_in:
            chat_val = st.text_input("輸入", label_visibility="collapsed", placeholder="請輸入指令...")
        with col_submit:
            chat_submit = st.form_submit_button("送出")
            
    # 分析結果匯出功能
    if st.session_state.hermes_msgs and len(st.session_state.hermes_msgs) > 1:
        export_data = {
            "chat_history": st.session_state.hermes_msgs,
            "yolo_results": st.session_state.get("yolo_results", None),
            "drawn_shapes": st.session_state.get("drawn_shapes", [])
        }
        json_str = json.dumps(export_data, indent=2, ensure_ascii=False)
        st.download_button(
            label="📥 匯出分析報告 (JSON)",
            data=json_str.encode("utf-8"),
            file_name="hermes_analysis_report.json",
            mime="application/json",
            use_container_width=True
        )

    prompt = chat_val if chat_submit and chat_val else None
    
    # 處理從 col_main 傳遞過來的 prompt
    if not prompt and st.session_state.hermes_msgs and st.session_state.hermes_msgs[-1]["role"] == "user":
        # Check if the last message was just appended by col_main and hasn't been answered
        # We know it hasn't been answered if the last message is 'user' and the one before is also 'user',
        # OR we just use a flag. Actually, popping it is safer if we just append it again below.
        if len(st.session_state.hermes_msgs) == 1 or st.session_state.hermes_msgs[-2]["role"] != "user":
            prompt = st.session_state.hermes_msgs[-1]["content"]
            st.session_state.hermes_msgs.pop()

    # 先在 container 內渲染已有的歷史訊息
    with chat_container:
        for msg in st.session_state.hermes_msgs:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    if prompt:
        st.session_state.hermes_msgs.append({"role": "user", "content": prompt})
        
        # 在 container 內渲染新的使用者訊息
        with chat_container:
            with st.chat_message("user"):
                st.markdown(prompt)

            # 在 container 內渲染新的 AI 訊息
            with st.chat_message("assistant"):
                with st.spinner("Hermes 思考與調用空間分析工具中..."):
                    import asyncio
                import time
                from typing import Dict, Any
                from pydantic import BaseModel, Field
                from analysis.spatial_tools import analyze_buffer, calculate_overlay_intersection
                from analysis.eo_tools import (
                    calculate_ndvi, classify_landcover, calculate_local_vari, 
                    detect_local_change, extract_local_water_features, classify_local_kmeans
                )
                import sys
                import os
                sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
                
                def detect_yolo_objects(geojson_polygon: Dict[str, Any]) -> Dict[str, Any]:
                    """
                    GIS Tool: YOLO Satellite Object Detection (衛星影像違建物件辨識)
                    
                    針對輸入的空間範圍執行 YOLO 影像辨識，尋找潛在違章建築。
                    """
                    from plugins.geo_expert.geo_database.image_recognition_detector import run_detector
                    import streamlit as st
                    from datetime import datetime
                    from analysis.gee_tools import get_s2_thumbnail
                    
                    coords = geojson_polygon['coordinates'][0]
                    west = min(c[0] for c in coords)
                    south = min(c[1] for c in coords)
                    east = max(c[0] for c in coords)
                    north = max(c[1] for c in coords)
                    bbox = {"west": west, "south": south, "east": east, "north": north}
                    
                    # 即時抓取 GEE 預覽圖
                    today_str = datetime.now().strftime("%Y-%m-%d")
                    gee_res = get_s2_thumbnail(bbox, "2024-01-01", today_str)
                    local_image_path = gee_res.get("local_path")
                    
                    req = {
                        "mode": "ultralytics_yolo",
                        "aoi": bbox
                    }
                    if local_image_path:
                        req["local_image_path"] = local_image_path
                        
                    result = run_detector(req)
                    
                    # 將辨識到的 GeoJSON 儲存到 session_state 供地圖渲染
                    if "geojson" in result and result["geojson"].get("features"):
                        st.session_state.yolo_results = result["geojson"]
                        
                    return result
                
                
                try:
                    from hermes_agent import HermesAgent, AgentConfig, Tool
                except ImportError:
                    import openai
                    import json
                    class Tool:
                        def __init__(self, name, description, args_schema, func):
                            self.name = name
                            self.description = description
                            self.args_schema = args_schema
                            self.func = func
                    class AgentConfig:
                        def __init__(self, base_url, api_key, model):
                            self.base_url = base_url
                            self.api_key = api_key
                            self.model = model
                    class HermesAgent:
                        def __init__(self, config, tools, system_prompt):
                            self.client = openai.AsyncOpenAI(base_url=config.base_url, api_key=config.api_key)
                            self.model = config.model
                            self.tools = tools
                            self.system_prompt = system_prompt
                        async def run(self, prompt):
                            openai_tools = []
                            for t in self.tools:
                                openai_tools.append({
                                    "type": "function",
                                    "function": {
                                        "name": t.name,
                                        "description": t.description,
                                        "parameters": t.args_schema.model_json_schema()
                                    }
                                })
                            messages = [
                                {"role": "system", "content": self.system_prompt},
                                {"role": "user", "content": prompt}
                            ]
                            class Result:
                                pass
                            res = Result()
                            res.tool_calls = []
                            res.output = ""
                            try:
                                kwargs = {
                                    "model": self.model,
                                    "messages": messages,
                                    "temperature": 0.7
                                }
                                if "gemma" not in self.model.lower():
                                    kwargs["tools"] = openai_tools

                                response = await self.client.chat.completions.create(**kwargs)
                                message = response.choices[0].message
                                res.output = message.content or ""
                                
                                # 🚨 [防呆攔截機制] 本地 Llama 3.2 有時會將 Tool JSON 直接輸出於內文，此機制會將其自動攔截並強制觸發底層 Python 運算！
                                if not message.tool_calls and ("'name':" in res.output or '"name":' in res.output):
                                    import re
                                    import ast
                                    try:
                                        cand = re.search(r"(\{['\"]name['\"].+?\})", res.output.replace('\n', ' '))
                                        if cand:
                                            pdict = ast.literal_eval(cand.group(1))
                                            if isinstance(pdict, dict) and "name" in pdict:
                                                class MockFunc:
                                                    def __init__(self, name, args):
                                                        self.name = name
                                                        self.arguments = json.dumps(args)
                                                class MockCall:
                                                    def __init__(self, name, args):
                                                        self.id = "call_hallucinated"
                                                        self.function = MockFunc(name, args)
                                                # 將幻覺轉化為正規 Tool Calls，交由下方執行引擎運行
                                                message.tool_calls = [MockCall(pdict['name'], pdict.get('parameters', pdict.get('arguments', {})))]
                                    except:
                                        pass

                                if message.tool_calls:
                                    messages.append(message)
                                    for call in message.tool_calls:
                                        res.tool_calls.append(type('Call', (object,), {'name': call.function.name})())
                                        func_name = call.function.name
                                        
                                        # 🛡️ 參數安全解析防呆 (處理 SDK 可能回傳 dict 或是 str 的差異)
                                        try:
                                            if isinstance(call.function.arguments, dict):
                                                args = call.function.arguments
                                            elif isinstance(call.function.arguments, str):
                                                args = json.loads(call.function.arguments)
                                            else:
                                                args = {}
                                        except:
                                            args = {}
                                            
                                        # 🔬 寫入物理偵錯日誌，追蹤本地模型真正傳遞的參數
                                        with open("debug_agent_calls.txt", "a", encoding="utf-8") as dbg_f:
                                            dbg_f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] 觸發工具: {func_name}\n傳入參數: {args}\n")

                                        tool = next((t for t in self.tools if t.name == func_name), None)
                                        if tool:
                                            try:
                                                # 🛠️ 超級防呆：如果本地小模型漏傳必填參數，自動替補為合理預設值，確保運算不中斷！
                                                if func_name == "classify_local_kmeans":
                                                    if not args.get("n_clusters"):
                                                        args["n_clusters"] = 3
                                                        
                                                tool_res = tool.func(**args)
                                                
                                                with open("debug_agent_calls.txt", "a", encoding="utf-8") as dbg_f:
                                                    dbg_f.write(f"✅ 運算成功！成果路徑已寫入。\n")
                                                    
                                                messages.append({
                                                    "role": "tool", 
                                                    "tool_call_id": call.id, 
                                                    "name": func_name, 
                                                    "content": str(tool_res)
                                                })
                                            except Exception as exec_err:
                                                with open("debug_agent_calls.txt", "a", encoding="utf-8") as dbg_f:
                                                    dbg_f.write(f"❌ 運算失敗。錯誤原因: {exec_err}\n")
                                                    
                                                messages.append({
                                                    "role": "tool", 
                                                    "tool_call_id": call.id, 
                                                    "name": func_name, 
                                                    "content": f"Error: {exec_err}"
                                                })
                                                
                                    # 雙輪對話：將成果給 LLM 生成終端答覆
                                    final_resp = await self.client.chat.completions.create(
                                        model=self.model,
                                        messages=messages,
                                        temperature=0.5
                                    )
                                    res.output = final_resp.choices[0].message.content or ""
                            except Exception as e:
                                err_msg = str(e)
                                if "No models loaded" in err_msg or "400" in err_msg:
                                    res.output = (
                                        "### ⚠️ LM Studio 回傳了 400 錯誤或未載入模型！\n\n"
                                        f"**實際錯誤訊息**：\n```text\n{err_msg}\n```\n\n"
                                        "請確認：\n"
                                        "1. 模型是否支援 Function Calling (Tools)。若使用 Gemma 模型，請確保它是 Instruct 版本。\n"
                                        "2. 模型名稱是否需要完全匹配。\n"
                                    )
                                else:
                                    res.output = f"呼叫本地 LLM 時發生錯誤 (請確認 LM Studio 是否已啟動，並於 localhost:1234 提供 Local Inference Server): {e}"
                            return res

                class AnalyzeBufferSchema(BaseModel):
                    geojson_polygon: Dict[str, Any] = Field(..., description="GeoJSON")
                    distance_m: float = Field(..., description="Distance")

                class CalculateNDVISchema(BaseModel):
                    geojson_polygon: Dict[str, Any] = Field(..., description="GeoJSON")
                    date_string: str = Field(..., description="Date")

                class CalculateLocalVARISchema(BaseModel):
                    geojson_polygon: Dict[str, Any] = Field(..., description="GeoJSON")
                    date_string: str = Field(..., description="Date")

                class DetectLocalChangeSchema(BaseModel):
                    tiff_before: str = Field(..., description="Before Image Date/Filename")
                    tiff_after: str = Field(..., description="After Image Date/Filename")

                class ExtractLocalWaterFeaturesSchema(BaseModel):
                    geojson_polygon: Dict[str, Any] = Field(..., description="GeoJSON")
                    date_string: str = Field(..., description="Date")

                class ClassifyLocalKMeansSchema(BaseModel):
                    geojson_polygon: Dict[str, Any] = Field(..., description="GeoJSON")
                    date_string: str = Field(..., description="Date")
                    n_clusters: int = Field(default=3, description="Number of clusters (K)")


                class CalculateOverlayIntersectionSchema(BaseModel):
                    target_table: str = Field(..., description="Table")
                    geojson_polygon: Dict[str, Any] = Field(None, description="GeoJSON")
                    geojson_file: str = Field(None, description="GeoJSON file path")

                class ClassifyLandcoverSchema(BaseModel):
                    geojson_polygon: Dict[str, Any] = Field(..., description="GeoJSON")
                    date_string: str = Field(..., description="Date")

                class DetectYOLOObjectsSchema(BaseModel):
                    geojson_polygon: Dict[str, Any] = Field(..., description="GeoJSON")

                buffer_tool = Tool(name="analyze_buffer", description="Buffer", args_schema=AnalyzeBufferSchema, func=analyze_buffer)
                ndvi_tool = Tool(name="calculate_ndvi", description="NDVI", args_schema=CalculateNDVISchema, func=calculate_ndvi)
                local_vari_tool = Tool(name="calculate_local_vari", description="Local VARI", args_schema=CalculateLocalVARISchema, func=calculate_local_vari)
                overlay_tool = Tool(name="calculate_overlay_intersection", description="Overlay", args_schema=CalculateOverlayIntersectionSchema, func=calculate_overlay_intersection)
                landcover_tool = Tool(name="classify_landcover", description="Landcover", args_schema=ClassifyLandcoverSchema, func=classify_landcover)
                
                change_tool = Tool(name="detect_local_change", description="Change Detection", args_schema=DetectLocalChangeSchema, func=detect_local_change)
                water_tool = Tool(name="extract_local_water_features", description="Water Extract", args_schema=ExtractLocalWaterFeaturesSchema, func=extract_local_water_features)
                kmeans_tool = Tool(name="classify_local_kmeans", description="K-Means Clustering", args_schema=ClassifyLocalKMeansSchema, func=classify_local_kmeans)
                yolo_tool = Tool(name="detect_yolo_objects", description="YOLO Satellite Detection", args_schema=DetectYOLOObjectsSchema, func=detect_yolo_objects)

                config = AgentConfig(base_url="http://localhost:1234/v1", api_key="lm-studio", model="local-model")
                
                # 動態載入 packs.json 的工作流程作為系統 prompt 的一部分
                import json
                from pathlib import Path
                packs_path = Path(__file__).resolve().parent.parent / "plugins" / "geo_expert" / "data" / "satellite_packs" / "packs.json"
                packs_prompt = ""
                if packs_path.exists():
                    try:
                        with open(packs_path, "r", encoding="utf-8") as f:
                            packs_data = json.load(f)
                            packs_prompt += "\n【進階衛星分析情境 (Satellite Packs)】\n如果使用者明確指定啟動以下情境，請結合你所能使用的各種工具（例如 NDVI, K-Means 等），並『嚴格按照』以下指定的報告架構與免責聲明產出最終的報告：\n"
                            for pack in packs_data.get("packs", []):
                                title = pack.get("title_zh", "")
                                sections = ", ".join(pack.get("report_sections", []))
                                notes = ", ".join(pack.get("safety_notes", []))
                                packs_prompt += f"- 情境名稱：【{title}】\n  報告架構：{sections}\n  免責聲明：{notes}\n"
                    except Exception as e:
                        pass
                
                system_prompt = (
                    "你現在是一個名為 Hermes 的專業空間執法 AI 助理。你的回答必須精準且符合事實。\n"
                    "請根據使用者的需求靈活選擇工具，不要死板地執行單一流程。\n"
                    "\n"
                    "【若使用者要求「違建盤查」】\n"
                    "1. 呼叫 calculate_overlay_intersection 取得環境敏感區 (目標表設為 'slopeland_conservation') 的邊界。\n"
                    "2. 呼叫 classify_landcover 或 detect_yolo_objects 分析該區域的建物覆蓋情況。\n"
                    "3. 再次呼叫 calculate_overlay_intersection 將前述回傳結果與合法建地 ('legal_buildings') 進行比對。\n"
                    "4. 回報最終結果。\n"
                    "\n"
                    "【若使用者要求「衛星影像高級分析」】\n"
                    "請直接呼叫對應的工具，無需執行上述的違建盤查流程：\n"
                    "- 「計算 NDVI / 植被健康度」: 呼叫 calculate_ndvi (或 calculate_local_vari 如果只需單張 VARI)。\n"
                    "- 「兩時期變異分析」: 呼叫 detect_local_change。\n"
                    "- 「水體特徵萃取」: 呼叫 extract_local_water_features。\n"
                    "- 「色彩分群分類」: 呼叫 classify_local_kmeans。\n"
                    "- 「YOLO 影像辨識」: 呼叫 detect_yolo_objects。\n"
                    + packs_prompt +
                    "\n"
                    "請務必詳述你的思考過程 (Thought)，並依序調用適當的工具 (Tool Calls)。"
                )
                agent = HermesAgent(
                    config=config, 
                    tools=[
                        buffer_tool, ndvi_tool, overlay_tool, landcover_tool, 
                        local_vari_tool, change_tool, water_tool, kmeans_tool, yolo_tool
                    ], 
                    system_prompt=system_prompt
                )
                
                try:
                    full_prompt = prompt
                    if st.session_state.get('drawn_shapes'):
                        latest_shape = st.session_state.drawn_shapes[-1]
                        geojson_str = json.dumps(latest_shape['geometry'], ensure_ascii=False)
                        full_prompt += f"\n\n【系統附帶資訊：使用者在地圖上框選了以下區域的 GeoJSON，可直接用於空間分析】\n{geojson_str}"

                    result = asyncio.run(agent.run(full_prompt))

                    # Main answer
                    st.markdown(result.output)

                    # Tool calls in collapsible expander with badges
                    if hasattr(result, 'tool_calls') and result.tool_calls:
                        with st.expander(f"🛠️ 工具調用紀錄（{len(result.tool_calls)} 次）", expanded=False):
                            badges = "".join(
                                f'<span class="tool-badge">✓ {c.name}</span>'
                                for c in result.tool_calls
                            )
                            st.markdown(badges, unsafe_allow_html=True)

                    full_md = result.output
                    if hasattr(result, 'tool_calls') and result.tool_calls:
                        full_md += "\n\n**🛠️ 工具調用：** " + ", ".join(f"`{c.name}`" for c in result.tool_calls)
                    st.session_state.hermes_msgs.append({"role": "assistant", "content": full_md})
                    st.session_state.agent_analysis_done = True

                except Exception as e:
                    error_msg = f"❌ 執行發生錯誤: {e}"
                    st.error(error_msg)
                    st.session_state.hermes_msgs.append({"role": "assistant", "content": error_msg})


    st.markdown("---")
    st.markdown("#### 🔍 物件屬性檢視區")
    with st.container(border=True):
        st.caption("請點擊左側地圖上的違建框以檢視詳細資訊。")
        st.write("目前尚未選取任何物件。")
        
    st.markdown("---")
    st.markdown("**👮 授權閘門 (Human-in-the-loop)**")
    btn_col1, btn_col2 = st.columns(2)
    with btn_col1:
        if st.button("✅ 同意並生成報告", type="primary", use_container_width=True):
            st.success("已同意，正在生成公文報告...")
    with btn_col2:
        if st.button("❌ 不同意 (終止)", use_container_width=True):
            st.error("已終止目前的查緝流程。")
