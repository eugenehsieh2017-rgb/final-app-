"""
agent_chat.py — Geo-Orchestrator 多輪對話式 Agent
=================================================
支援：
  • 對話記憶體 (messages list 持久化)
  • 主動反問缺失參數（System Prompt 約束）
  • while True 終端機互動迴圈
  • LM Studio / 任何 OpenAI 相容端點
"""

import asyncio
import json
import os
import re
import sys
import ast
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

# Windows 編碼修正
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")

# ---------------------------------------------------------------------------
# 路徑設定
# ---------------------------------------------------------------------------
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent))

# ---------------------------------------------------------------------------
# 引入空間工具
# ---------------------------------------------------------------------------
from analysis.spatial_tools import analyze_buffer, calculate_overlay_intersection
from analysis.eo_tools import (
    calculate_ndvi, classify_landcover, calculate_local_vari,
    detect_local_change, extract_local_water_features, classify_local_kmeans,
    run_cloud_feature_pipeline, generate_openeo_bbox,
)

# ---------------------------------------------------------------------------
# Tool / AgentConfig 定義（優先使用 hermes_agent，否則 fallback）
# ---------------------------------------------------------------------------
try:
    from hermes_agent import HermesAgent, AgentConfig, Tool
    print("✅ 使用 hermes_agent 套件")
except ImportError:
    import openai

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

# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class AnalyzeBufferSchema(BaseModel):
    geojson_polygon: Dict[str, Any] = Field(..., description="幾何圖形 GeoJSON (SRID 4326)")
    distance_m: float = Field(..., description="緩衝距離 (公尺)")

class CalculateNDVISchema(BaseModel):
    geojson_polygon: Dict[str, Any] = Field(..., description="幾何圖形 GeoJSON")
    date_string: str = Field(..., description="日期 YYYY-MM-DD")

class CalculateLocalVARISchema(BaseModel):
    tiff_filename: str = Field(..., description="本地影像檔名，例如 Mataan_2025-10-16.tif")

class DetectLocalChangeSchema(BaseModel):
    tiff_before: str = Field(..., description="較早期影像檔名或日期")
    tiff_after:  str = Field(..., description="較晚期影像檔名或日期")

class ExtractLocalWaterFeaturesSchema(BaseModel):
    tiff_filename: str = Field(..., description="影像檔名")

class ClassifyLocalKMeansSchema(BaseModel):
    tiff_filename: str = Field(..., description="影像檔名")
    n_clusters: int = Field(default=3, description="分群數 K")

class CalculateOverlayIntersectionSchema(BaseModel):
    target_table: str = Field(..., description="目標資料表，例如 conservation_zones")
    geojson_polygon: Optional[Dict[str, Any]] = Field(None, description="GeoJSON 幾何")
    geojson_file: Optional[str] = Field(None, description="GeoJSON 檔案路徑")

class ClassifyLandcoverSchema(BaseModel):
    geojson_polygon: Dict[str, Any] = Field(..., description="幾何圖形 GeoJSON")
    date_string: str = Field(..., description="日期 YYYY-MM-DD")

class RunCloudFeaturePipelineSchema(BaseModel):
    bbox: Dict[str, float] = Field(
        ...,
        description=(
            "WGS84 空間範圍，格式：{\"west\":float,\"south\":float,\"east\":float,\"north\":float}。"
            "可直接使用 generate_openeo_bbox() 的輸出。"
        )
    )
    date_start: str = Field(..., description="時間起點 YYYY-MM-DD，例 2024-08-01")
    date_end:   str = Field(..., description="時間終點 YYYY-MM-DD，例 2024-08-31")
    threshold: float = Field(default=0.5, description="雲遣罩門櫯倦 0.0–1.0，預設 0.5")
    feature_bands: list = Field(
        default=None,
        description="要保留的波段名稱清單，例 [\"B02\",\"B04\",\"B08\"];傳 null 表保留全部波段"
    )

# ---------------------------------------------------------------------------
# Tool 清單
# ---------------------------------------------------------------------------
ALL_TOOLS = [
    Tool("analyze_buffer",
         "建立緩衝區，需要 geojson_polygon 與 distance_m。",
         AnalyzeBufferSchema, analyze_buffer),
    Tool("calculate_ndvi",
         "計算 NDVI，需要 geojson_polygon 與 date_string (YYYY-MM-DD)。",
         CalculateNDVISchema, calculate_ndvi),
    Tool("calculate_local_vari",
         "本地 RGB 影像 VARI 植被指數，需要 tiff_filename。",
         CalculateLocalVARISchema, calculate_local_vari),
    Tool("detect_local_change",
         "兩時期變異分析，需要 tiff_before 與 tiff_after 兩個影像檔名/日期。",
         DetectLocalChangeSchema, detect_local_change),
    Tool("extract_local_water_features",
         "水體指數萃取，需要 tiff_filename。",
         ExtractLocalWaterFeaturesSchema, extract_local_water_features),
    Tool("classify_local_kmeans",
         "K-Means 無監督分類，需要 tiff_filename，可選 n_clusters (預設 3)。",
         ClassifyLocalKMeansSchema, classify_local_kmeans),
    Tool("calculate_overlay_intersection",
         "PostGIS 疊合分析，需要 target_table 以及 geojson_polygon 或 geojson_file。",
         CalculateOverlayIntersectionSchema, calculate_overlay_intersection),
    Tool("classify_landcover",
         "土地覆蓋分類，需要 geojson_polygon 與 date_string。",
         ClassifyLandcoverSchema, classify_landcover),
    Tool("run_cloud_feature_pipeline",
         ("雲遣罩+特徵擷取 Pipeline（Web Editor 封裝版）："
          "全自動下載 GeoTIFF 回傳本機续對路徑。"
          "必填 bbox（west/south/east/north）、date_start、date_end；"
          "可選 threshold（預設 0.5）、feature_bands（預設全波段）。"),
         RunCloudFeaturePipelineSchema, run_cloud_feature_pipeline),
]

# ---------------------------------------------------------------------------
# 系統提示詞 — 強制參數驗證、禁止幻覺
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """你是「Geo-Orchestrator」平台的專業空間分析 AI 助理，代號 Antigravity。

【核心行為準則】
1. 參數驗證優先：在呼叫任何工具之前，你必須先逐一確認使用者提供的資訊是否滿足該工具的所有必填參數 (Required Arguments)。
2. 禁止幻覺：如果任何必填參數缺失，你絕對不可以自行捏造、猜測或假設數值。你必須暫停工具呼叫，用自然語言向使用者反問，明確指出「缺少哪個參數、這個參數應填入什麼格式的資料」。
3. 記住上下文：你具備多輪對話記憶，使用者在前幾輪提供的地號、日期、座標等資訊，你應在後續回合直接沿用，無需重複詢問。
4. 逐步執行：若任務需要多個工具，每步完成後回報結果，再執行下一步，不要一次性排入所有工具。

【可用工具與其必填參數】
- analyze_buffer：必填 geojson_polygon (GeoJSON), distance_m (公尺數字)
- calculate_ndvi：必填 geojson_polygon (GeoJSON), date_string (YYYY-MM-DD)
- calculate_local_vari：必填 tiff_filename （影像檔名）
- detect_local_change：必填 tiff_before （較早影像）、tiff_after （較晚影像）
- extract_local_water_features：必填 tiff_filename
- classify_local_kmeans：必填 tiff_filename；選填 n_clusters （預設 3）
- calculate_overlay_intersection：必填 target_table；必填 geojson_polygon 或 geojson_file 擇一
- classify_landcover：必填 geojson_polygon、date_string
- run_cloud_feature_pipeline：必填 bbox (west/south/east/north)、date_start、date_end；
  可選 threshold (預設 0.5)、feature_bands (預設 None=全波段)。
  結果為本機 .tiff 絕對路徑。

【反問範例】
使用者說「幫我分析植被」→ 你應回答：「好的，我需要以下資訊才能執行分析：1) 請提供分析區域的座標或 GeoJSON；2) 請提供分析日期（格式 YYYY-MM-DD）。」

【都市計畫 SOP 工作流】
違章建築盤查：
  1. calculate_overlay_intersection (target_table='conservation_zones') 取得保育區邊界
  2. classify_landcover (geojson_polygon=上步結果, date_string=使用者指定日期) 分析建物
  3. calculate_overlay_intersection (geojson_file=上步 file_path, target_table='legal_buildings') 扣除合法建地
  4. 匯總違建位置與面積

請用繁體中文回應，語氣專業且清晰。"""

# ---------------------------------------------------------------------------
# 多輪對話 Agent（核心）
# ---------------------------------------------------------------------------
class ConversationalAgent:
    """
    維護 messages list，支援多輪對話記憶與參數反問。
    """

    def __init__(self, config: AgentConfig, tools: list):
        import openai as _oai
        self.client = _oai.AsyncOpenAI(
            base_url=config.base_url,
            api_key=config.api_key
        )
        self.model = config.model
        self.tools = tools
        # 持久化訊息歷史（不含 system，system 每次重建）
        self.history: List[Dict] = []

        # 建立 OpenAI function-calling 格式的工具描述
        self.openai_tools = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.args_schema.model_json_schema(),
                },
            }
            for t in self.tools
        ]

    def _build_messages(self) -> List[Dict]:
        """組合 [system] + history 送給 LLM。"""
        return [{"role": "system", "content": SYSTEM_PROMPT}] + self.history

    def _parse_args(self, raw) -> Dict:
        """安全解析 Tool Call 的 arguments（可能是 str 或 dict）。"""
        if isinstance(raw, dict):
            return raw
        try:
            return json.loads(raw)
        except Exception:
            try:
                return ast.literal_eval(str(raw))
            except Exception:
                return {}

    def _hallucination_intercept(self, content: str):
        """偵測模型將 Tool JSON 輸出於內文時自動攔截。"""
        if not content:
            return None
        if '"name":' not in content and "'name':" not in content:
            return None
        try:
            cand = re.search(r'(\{[\'"]name[\'"].+?\})', content.replace('\n', ' '))
            if cand:
                pdict = ast.literal_eval(cand.group(1))
                if isinstance(pdict, dict) and "name" in pdict:
                    return pdict
        except Exception:
            pass
        return None

    async def _execute_tool(self, func_name: str, args: Dict) -> str:
        """執行對應的 Python 函式，回傳字串結果。"""
        tool = next((t for t in self.tools if t.name == func_name), None)
        if not tool:
            return f"[錯誤] 找不到工具：{func_name}"
        try:
            result = tool.func(**args)
            return str(result)
        except Exception as e:
            return f"[工具執行錯誤] {func_name}: {e}"

    async def chat(self, user_input: str) -> str:
        """
        送出一輪使用者訊息，處理 Tool Call / 反問 / 正常回覆，
        更新 history，回傳最終 AI 文字。
        """
        # 加入使用者訊息
        self.history.append({"role": "user", "content": user_input})

        messages = self._build_messages()

        # ── 第一次 LLM 呼叫 ──────────────────────────────────────────────
        kwargs: Dict = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.4,
        }
        # gemma 等部分本地模型不支援 tools 參數
        if "gemma" not in self.model.lower():
            kwargs["tools"] = self.openai_tools

        response = await self.client.chat.completions.create(**kwargs)
        msg = response.choices[0].message
        ai_content = msg.content or ""

        # ── 幻覺攔截 ─────────────────────────────────────────────────────
        if not getattr(msg, "tool_calls", None):
            halluc = self._hallucination_intercept(ai_content)
            if halluc:
                print(f"\n🚨 [幻覺攔截] 偵測到內文 Tool JSON，強制執行：{halluc['name']}")
                tool_result = await self._execute_tool(
                    halluc["name"],
                    halluc.get("parameters", halluc.get("arguments", {}))
                )
                self.history.append({"role": "assistant", "content": ai_content})
                self.history.append({
                    "role": "user",
                    "content": f"[系統自動注入] 工具 {halluc['name']} 執行結果：{tool_result}\n請根據此結果繼續回覆使用者。"
                })
                follow = await self.client.chat.completions.create(
                    model=self.model,
                    messages=self._build_messages(),
                    temperature=0.4,
                )
                final = follow.choices[0].message.content or ""
                self.history.append({"role": "assistant", "content": final})
                return final

        # ── 正常 Tool Call 流程 ───────────────────────────────────────────
        if getattr(msg, "tool_calls", None):
            # 將 assistant 訊息（含 tool_calls）加入 history
            # 注意：history 儲存 dict，需序列化 tool_calls
            tool_calls_serialized = []
            for tc in msg.tool_calls:
                tool_calls_serialized.append({
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    }
                })
            self.history.append({
                "role": "assistant",
                "content": ai_content,
                "tool_calls": tool_calls_serialized,
            })

            # 執行每個 Tool
            for tc in msg.tool_calls:
                func_name = tc.function.name
                args = self._parse_args(tc.function.arguments)

                print(f"\n   🔧 呼叫工具：{func_name}")
                print(f"   📋 參數：{json.dumps(args, ensure_ascii=False)}")

                result_str = await self._execute_tool(func_name, args)
                print(f"   ✅ 結果：{result_str[:120]}{'…' if len(result_str)>120 else ''}")

                self.history.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": func_name,
                    "content": result_str,
                })

            # ── 第二次 LLM 呼叫：整合工具結果產生最終回覆 ──────────────
            final_resp = await self.client.chat.completions.create(
                model=self.model,
                messages=self._build_messages(),
                temperature=0.4,
            )
            final_text = final_resp.choices[0].message.content or ""
            self.history.append({"role": "assistant", "content": final_text})
            return final_text

        # ── 純文字回覆（反問 / 一般對話）────────────────────────────────
        self.history.append({"role": "assistant", "content": ai_content})
        return ai_content

    def clear_history(self):
        """重置對話記憶。"""
        self.history = []
        print("🗑️  對話記憶已清除。\n")

    def show_history(self):
        """顯示目前的對話記憶摘要。"""
        print(f"\n📜 對話記憶共 {len(self.history)} 則訊息：")
        for i, m in enumerate(self.history, 1):
            role = m["role"]
            content = str(m.get("content") or "")[:60]
            has_tc = "🔧" if m.get("tool_calls") else ""
            print(f"  [{i}] {role:10s} {has_tc} {content}{'…' if len(str(m.get('content',''))>60) else ''}")
        print()


# ---------------------------------------------------------------------------
# 主程式 — 互動式 CLI 迴圈
# ---------------------------------------------------------------------------
async def main():
    print("=" * 58)
    print("  🌍 Geo-Orchestrator — 多輪對話式 AI Agent")
    print("=" * 58)
    print("  指令提示：")
    print("    /clear   — 清除對話記憶（重新開始）")
    print("    /history — 查看對話記憶摘要")
    print("    /tools   — 列出可用工具清單")
    print("    exit     — 離開程式")
    print("=" * 58)

    config = AgentConfig(
        base_url=os.getenv("LM_STUDIO_URL", "http://localhost:1234/v1"),
        api_key=os.getenv("LM_STUDIO_KEY", "lm-studio"),
        model=os.getenv("LM_STUDIO_MODEL", "local-model"),
    )

    agent = ConversationalAgent(config=config, tools=ALL_TOOLS)

    print(f"\n✅ 已連接至：{config.base_url}  模型：{config.model}")
    print("💬 請開始輸入您的任務指令（例如：「幫我檢查馬太鞍的農地有沒有違章工廠」）\n")

    while True:
        try:
            user_input = input("👤 您: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n👋 掰掰！")
            break

        # 指令處理
        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit", "bye"):
            print("👋 掰掰！")
            break
        if user_input == "/clear":
            agent.clear_history()
            continue
        if user_input == "/history":
            agent.show_history()
            continue
        if user_input == "/tools":
            print("\n🛠️  可用工具：")
            for t in ALL_TOOLS:
                print(f"  • {t.name}")
                print(f"    {t.description}")
            print()
            continue

        # 送出給 Agent
        print("\n🤖 Antigravity 思考中…")
        try:
            reply = await agent.chat(user_input)
            print(f"\n🤖 Antigravity: {reply}\n")
            print("-" * 56)
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"\n❌ 發生錯誤：{e}")
            print("   （請確認 LM Studio 已啟動並於 localhost:1234 提供服務）\n")


if __name__ == "__main__":
    asyncio.run(main())
