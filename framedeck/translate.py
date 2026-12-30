"""提示词翻译：结构原样保留（括号权重、<lora:…>、embedding:… 都不动），只把英文词/短语译成中文。

引擎顺序：自定义（OpenAI 兼容接口 / DeepL，需自己填 key）→ MyMemory 免费 → Google 免费 → 有道免费 → LibreTranslate（可选）。
全部不可用时退回内置常用 tag 词典；任何失败都不影响出图（保留英文）。
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse

import requests

from .config import app_data_dir

# --------------------------------------------------------------------------- #
#  内置词典（Stable Diffusion / Danbooru 常用词）
# --------------------------------------------------------------------------- #
DICT: dict[str, str] = {
    # 质量 / 风格
    "masterpiece": "杰作", "best quality": "最佳质量", "high quality": "高质量", "ultra detailed": "超精细细节",
    "highly detailed": "高度细致", "extremely detailed": "极致细节", "detailed": "细致", "8k": "8K分辨率", "4k": "4K分辨率",
    "hd": "高清", "uhd": "超高清", "absurdres": "超高分辨率", "highres": "高分辨率", "raw photo": "原始照片",
    "photorealistic": "照片级写实", "realistic": "写实", "photo": "照片", "anime": "动漫", "manga": "漫画",
    "illustration": "插画", "watercolor": "水彩", "oil painting": "油画", "sketch": "素描", "lineart": "线稿",
    "flat color": "平涂上色", "cel shading": "赛璐璐上色", "pixel art": "像素画", "3d": "3D", "3d render": "3D渲染",
    "concept art": "概念艺术", "cinematic": "电影感", "cinematic lighting": "电影感光效", "studio lighting": "影棚光",
    "soft lighting": "柔和光线", "dramatic lighting": "戏剧性光效", "rim light": "轮廓光", "backlighting": "逆光",
    "natural light": "自然光", "volumetric lighting": "体积光", "depth of field": "景深", "bokeh": "焦外虚化",
    "sharp focus": "清晰对焦", "detailed background": "精致背景", "simple background": "简单背景",
    "white background": "白色背景", "black background": "黑色背景", "gradient background": "渐变背景",
    # 人物
    "1girl": "1名女孩", "1boy": "1名男孩", "2girls": "2名女孩", "2boys": "2名男孩", "solo": "单人",
    "multiple girls": "多名女孩", "multiple boys": "多名男孩", "girl": "女孩", "boy": "男孩", "woman": "女人",
    "man": "男人", "female": "女性", "male": "男性", "portrait": "肖像", "face": "脸", "upper body": "上半身",
    "lower body": "下半身", "full body": "全身", "cowboy shot": "七分身镜头", "close-up": "特写", "profile": "侧脸",
    "looking at viewer": "看着镜头", "looking away": "看向别处", "looking back": "回头看", "smile": "微笑",
    "happy": "开心", "sad": "难过", "angry": "生气", "blush": "脸红", "serious": "严肃", "expressionless": "面无表情",
    "open mouth": "张嘴", "closed mouth": "闭嘴", "tears": "眼泪", "smug": "得意", "surprised": "惊讶",
    "long hair": "长发", "short hair": "短发", "medium hair": "中长发", "very long hair": "超长发", "twin tails": "双马尾",
    "ponytail": "马尾", "bun": "丸子头", "braid": "辫子", "bangs": "刘海", "blue eyes": "蓝眼睛", "red eyes": "红眼睛",
    "green eyes": "绿眼睛", "yellow eyes": "黄眼睛", "purple eyes": "紫眼睛", "brown eyes": "棕眼睛", "black eyes": "黑眼睛",
    "white hair": "白发", "black hair": "黑发", "brown hair": "棕发", "blonde hair": "金发", "blue hair": "蓝发",
    "pink hair": "粉发", "red hair": "红发", "silver hair": "银发", "purple hair": "紫发", "green hair": "绿发",
    "glasses": "眼镜", "hat": "帽子", "ribbon": "丝带", "hairband": "发带", "earrings": "耳环", "necklace": "项链",
    # 服装
    "dress": "连衣裙", "white dress": "白色连衣裙", "black dress": "黑色连衣裙", "red dress": "红色连衣裙",
    "blue dress": "蓝色连衣裙", "skirt": "裙子", "pleated skirt": "百褶裙", "shirt": "衬衫", "t-shirt": "T恤",
    "jacket": "夹克", "coat": "外套", "hoodie": "连帽衫", "sweater": "毛衣", "uniform": "制服",
    "school uniform": "校服", "sailor uniform": "水手服", "kimono": "和服", "hanfu": "汉服", "chinese clothes": "中式服装",
    "qipao": "旗袍", "maid outfit": "女仆装", "maid": "女仆", "nurse": "护士", "witch": "女巫", "armor": "铠甲",
    "cape": "披风", "cloak": "斗篷", "boots": "靴子", "high heels": "高跟鞋", "gloves": "手套", "scarf": "围巾",
    "swimsuit": "泳装", "bikini": "比基尼", "pajamas": "睡衣", "suit": "西装", "tie": "领带", "hood": "兜帽",
    # 动作 / 构图
    "standing": "站立", "sitting": "坐着", "lying": "躺着", "walking": "走路", "running": "奔跑", "jumping": "跳跃",
    "dancing": "跳舞", "sleeping": "睡觉", "reading": "阅读", "holding": "拿着", "holding sword": "手持剑",
    "holding flower": "拿着花", "holding umbrella": "撑着伞", "arms up": "举起双臂", "arms behind back": "双手背在身后",
    "hand on hip": "单手叉腰", "hand up": "抬手", "peace sign": "比耶", "waving": "挥手", "hug": "拥抱",
    "kiss": "亲吻", "kneeling": "跪着", "leaning forward": "身体前倾", "from above": "俯视角度", "from below": "仰视角度",
    "from side": "侧面视角", "from behind": "背面视角", "dynamic pose": "动感姿势", "dynamic angle": "动感视角",
    # 场景 / 物件
    "scenery": "风景", "landscape": "风景画", "outdoors": "户外", "indoors": "室内", "night": "夜晚", "night sky": "夜空",
    "day": "白天", "sunset": "日落", "sunrise": "日出", "sun": "太阳", "moon": "月亮", "full moon": "满月", "stars": "星星",
    "starry sky": "星空", "sky": "天空", "blue sky": "蓝天", "clouds": "云", "cloudy": "多云", "rain": "雨",
    "rainy day": "雨天", "snow": "雪", "snowing": "下雪", "wind": "风", "fog": "雾", "ocean": "海洋", "sea": "大海",
    "beach": "海滩", "river": "河流", "lake": "湖泊", "waterfall": "瀑布", "mountain": "山", "mountains": "群山",
    "forest": "森林", "tree": "树", "trees": "树木", "flower": "花", "flowers": "花朵", "grass": "草地", "field": "田野",
    "garden": "花园", "cherry blossoms": "樱花", "village": "村庄", "city": "城市", "cityscape": "城市风光",
    "street": "街道", "streetlights": "路灯", "room": "房间", "bedroom": "卧室", "classroom": "教室", "kitchen": "厨房",
    "cafe": "咖啡馆", "library": "图书馆", "castle": "城堡", "palace": "宫殿", "temple": "寺庙", "church": "教堂",
    "ruins": "废墟", "bridge": "桥", "tower": "塔", "boat": "小船", "train": "火车", "car": "汽车",
    "cat": "猫", "dog": "狗", "bird": "鸟", "fish": "鱼", "butterfly": "蝴蝶", "dragon": "龙", "horse": "马",
    "wolf": "狼", "fox": "狐狸", "rabbit": "兔子", "sword": "剑", "book": "书", "flower petals": "花瓣",
    "petals": "花瓣", "wings": "翅膀", "angel": "天使", "angel wings": "天使翅膀", "devil": "恶魔", "demon": "恶魔",
    "halo": "光环", "crown": "王冠", "umbrella": "雨伞", "lantern": "灯笼", "candle": "蜡烛", "fire": "火焰",
    "fireworks": "烟花", "mirror": "镜子", "window": "窗户", "door": "门", "chair": "椅子", "table": "桌子",
    # 氛围 / 其它
    "cyberpunk": "赛博朋克", "steampunk": "蒸汽朋克", "fantasy": "奇幻", "sci-fi": "科幻", "sci-fi fantasy": "科幻奇幻",
    "gothic": "哥特", "vintage": "复古", "retro": "怀旧", "pastel colors": "马卡龙色", "pastel": "柔和粉彩色",
    "vibrant": "鲜艳", "colorful": "色彩缤纷", "monochrome": "单色", "greyscale": "灰度", "dark": "暗黑", "dark fantasy": "黑暗奇幻",
    "horror": "恐怖", "romantic": "浪漫", "cute": "可爱", "kawaii": "可爱", "beautiful": "美丽", "elegant": "优雅",
    "mysterious": "神秘", "dreamy": "梦幻", "ethereal": "空灵", "magical": "魔法", "magic": "魔法", "glowing": "发光",
    "shine": "闪耀", "sparkle": "闪光", "light particles": "光粒子", "particles": "粒子", "smoke": "烟雾", "mist": "薄雾",
    "high contrast": "高对比度", "low angle": "低角度", "wide shot": "远景", "summer": "夏天", "winter": "冬天",
    "autumn": "秋天", "spring": "春天", "festival": "节日", "wedding": "婚礼", "school": "学校", "teacher": "老师",
    "student": "学生", "warrior": "战士", "knight": "骑士", "princess": "公主", "prince": "王子", "queen": "女王",
    "king": "国王", "samurai": "武士", "ninja": "忍者", "elf": "精灵", "mermaid": "美人鱼", "vampire": "吸血鬼",
    "robot": "机器人", "mecha": "机甲", "soldier": "士兵", "businessman": "商人", "doctor": "医生", "chef": "厨师",
}

_MASK_RE = re.compile(r"<[^<>]{1,200}>|\bembedding:[A-Za-z0-9_.\-]+|\bhypernet:[A-Za-z0-9_.\-]+")
_RUN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’\-]*(?:[ \t]+[A-Za-z0-9][A-Za-z0-9'’\-]*)*")
_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’\-]*")
_PH_RE = re.compile(r"\x00(\d+)\x00")


class TranslationUnavailable(Exception):
    pass


class Translator:
    def __init__(self):
        self._lock = threading.Lock()
        self._cache: dict[str, str] = {}
        self._bad: set[str] = set()        # 本次会话里确认翻不出来的 run
        self._dead: dict[str, float] = {}   # 引擎冷却：name -> 解禁时间
        self._cache_loaded = False
        self._cache_dirty = 0
        self._fails: dict[str, int] = {}    # 引擎连续异常次数（一次异常不立刻判死，避免误伤）
        self._session = requests.Session()
        self._session.trust_env = False
        self.last_engine = ""

    # ---------------------------------------------------------------- cache
    def _cache_path(self):
        return app_data_dir() / "translate_cache.json"

    def _load_cache(self):
        if self._cache_loaded:
            return
        self._cache_loaded = True
        try:
            p = self._cache_path()
            if p.exists():
                d = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    self._cache = {str(k): str(v) for k, v in d.items() if isinstance(k, str) and isinstance(v, str)}
        except Exception:
            self._cache = {}

    def _save_cache(self):
        try:
            p = self._cache_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            items = list(self._cache.items())[-4000:]
            p.write_text(json.dumps(dict(items), ensure_ascii=False), encoding="utf-8")
            self._cache_dirty = 0
        except Exception:
            pass

    # ---------------------------------------------------------------- 词典
    @staticmethod
    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", s.strip().lower())

    def _dict_lookup(self, run: str):
        """返回 (译文, 是否完整覆盖)。按最长短语优先切词。"""
        key = self._norm(run)
        if key in DICT:
            return DICT[key], True
        words = key.split(" ")
        out: list[str] = []
        i, covered = 0, 0
        while i < len(words):
            hit = None
            for span in range(min(4, len(words) - i), 0, -1):
                phrase = " ".join(words[i:i + span])
                if phrase in DICT:
                    hit = (DICT[phrase], span)
                    break
            if hit:
                out.append(hit[0])
                covered += hit[1]
                i += hit[1]
            else:
                out.append(words[i])
                i += 1
        return " ".join(out), covered == len(words)

    # ---------------------------------------------------------------- 引擎
    def _cool(self, name: str) -> bool:
        until = self._dead.get(name)
        return until is not None and time.time() < until

    def _mark_dead(self, name: str, seconds: float = 90.0):
        self._dead[name] = time.time() + seconds

    def _http_json(self, method: str, url: str, timeout=(3.5, 7), **kw):
        r = self._session.request(method, url, timeout=timeout, **kw)
        if r.status_code != 200:
            raise TranslationUnavailable(f"HTTP {r.status_code}")
        return r.json()

    def _clean(self, s: str) -> str:
        s = str(s or "").strip().strip('"“”').strip()
        s = re.sub(r"\s+", " ", s)
        return s

    def _eng_openai(self, run: str, st: dict) -> str:
        base = str(st.get("openai_base") or "").strip().rstrip("/")
        key = str(st.get("openai_key") or "").strip()
        if not base:
            raise TranslationUnavailable("未配置")
        # 本机地址（如 Ollama / LM Studio）不需要 Key；远程地址必须有 Key
        host = (urllib.parse.urlparse(base).hostname or "").lower()
        if not key and host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
            raise TranslationUnavailable("未配置 Key")
        # Key 的传输守卫：远程必须 https（不发明文 http）
        if key and host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0") and (urllib.parse.urlparse(base).scheme or "").lower() != "https":
            raise TranslationUnavailable("远程翻译接口必须用 https")
        headers = {"Authorization": "Bearer " + key} if key else {}
        data = self._http_json("POST", base + "/chat/completions", headers=headers, json={
            "model": st.get("openai_model") or "deepseek-chat", "temperature": 0.1, "stream": False,
            "messages": [
                {"role": "system", "content": "你是 AI 绘画提示词翻译。把用户给的英文（可能是标签或短语）译成简体中文，只输出译文，不要解释、不要加引号。"},
                {"role": "user", "content": run}]}, timeout=(4, 20))
        return self._clean(data["choices"][0]["message"]["content"])

    def _eng_deepl(self, run: str, st: dict) -> str:
        key = str(st.get("deepl_key") or "").strip()
        if not key:
            raise TranslationUnavailable("未配置")
        host = "https://api-free.deepl.com" if key.endswith(":fx") else "https://api.deepl.com"
        data = self._http_json("POST", host + "/v2/translate", headers={"Authorization": "DeepL-Auth-Key " + key},
                               data={"text": run, "target_lang": "ZH"})
        return self._clean(data["translations"][0]["text"])

    def _eng_mymemory(self, run: str, st: dict) -> str:
        data = self._http_json("GET", "https://api.mymemory.translated.net/get", params={"q": run, "langpair": "en|zh-CN"}, timeout=(3.5, 8))
        status = data.get("responseStatus")
        out = self._clean(((data.get("responseData") or {}).get("translatedText")) or "")
        if str(status) != "200" or not out or "MYMEMORY WARNING" in out.upper() or "INVALID" in out.upper():
            raise TranslationUnavailable(f"MyMemory 返回异常（{status}）")
        return out

    def _eng_google(self, run: str, st: dict) -> str:
        data = self._http_json("GET", "https://translate.googleapis.com/translate_a/single",
                               params={"client": "gtx", "sl": "en", "tl": "zh-CN", "dt": "t", "q": run}, timeout=(2.5, 5))
        out = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and isinstance(seg[0], str))
        out = self._clean(out)
        if not out:
            raise TranslationUnavailable("Google 返回空")
        return out

    def _eng_youdao(self, run: str, st: dict) -> str:
        data = self._http_json("GET", "https://fanyi.youdao.com/translate", params={"doctype": "json", "type": "EN2ZH_CN", "i": run}, timeout=(2.5, 5))
        out = "".join("".join(x.get("tgt", "") for x in para) for para in data.get("translateResult") or [])
        out = self._clean(out)
        if not out:
            raise TranslationUnavailable("有道返回空")
        return out

    def _eng_libre(self, run: str, st: dict) -> str:
        url = str(st.get("libre_url") or "").strip().rstrip("/")
        if not url:
            raise TranslationUnavailable("未配置")
        payload = {"q": run, "source": "en", "target": "zh", "format": "text"}
        if st.get("libre_key"):
            payload["api_key"] = st["libre_key"]
        data = self._http_json("POST", url + "/translate", json=payload)
        out = self._clean(data.get("translatedText") or "")
        if not out:
            raise TranslationUnavailable("LibreTranslate 返回空")
        return out

    def _engines(self, st: dict):
        """按优先级返回 [(名字, 函数)]；只保留已启用且未冷却的。"""
        lst = []
        if str(st.get("custom_mode") or "none") == "openai" or (st.get("openai_key") and str(st.get("custom_mode")) == "openai"):
            lst.append(("AI 接口", self._eng_openai))
        if str(st.get("custom_mode")) == "deepl":
            lst.append(("DeepL", self._eng_deepl))
        if st.get("libre_url") and st.get("libre_key"):
            lst.append(("LibreTranslate", self._eng_libre))
        if st.get("free_mymemory", False):
            lst.append(("MyMemory", self._eng_mymemory))
        if st.get("free_google", False):
            lst.append(("Google", self._eng_google))
        if st.get("free_youdao", False):
            lst.append(("有道", self._eng_youdao))
        return [(n, f) for n, f in lst if not self._cool(n)]

    MAX_CHUNK = 180      # 单次请求最多这么多字符；更长的整句按词边界切块，避免整段被拒
    MAX_RUN = 1200       # 单个片段超过这个长度直接放弃（提示词里基本不会出现）

    def _split_chunks(self, run: str) -> list[str]:
        """把长片段按词边界切成不超过 MAX_CHUNK 字符的小块（超长单词硬切）。"""
        if len(run) <= self.MAX_CHUNK:
            return [run]
        chunks: list[str] = []
        cur = ""
        for w in run.split(" "):
            cand = (cur + " " + w).strip()
            if len(cand) > self.MAX_CHUNK and cur:
                chunks.append(cur)
                cur = w
            else:
                cur = cand
        if cur:
            chunks.append(cur)
        out: list[str] = []
        for c in chunks:
            while len(c) > self.MAX_CHUNK * 2:
                out.append(c[: self.MAX_CHUNK])
                c = c[self.MAX_CHUNK:]
            out.append(c)
        return out

    def _translate_run(self, run: str, st: dict) -> str | None:
        """译一个英文片段；返回译文或 None（翻不出）。长句先切块再逐块翻译，全部成功才返回。"""
        chunks = self._split_chunks(run)
        if len(chunks) == 1:
            return self._translate_one(run, st)
        parts: list[str] = []
        for c in chunks:
            got = self._translate_one(c, st)
            if not got:
                return None
            parts.append(got)
        return " ".join(parts)

    def _translate_one(self, run: str, st: dict) -> str | None:
        """译一个不超过 MAX_CHUNK 左右的片段；返回译文或 None（翻不出）。"""
        key = self._norm(run)
        with self._lock:
            self._load_cache()
            if key in self._cache:
                return self._cache[key]
            if key in self._bad:
                return None
        if len(run) > self.MAX_CHUNK * 2 or not re.search(r"[A-Za-z]", run):
            return None
        got_reply = False       # 是否有引擎真的回了话（只是内容不合格）；网络/限流异常不算
        for name, fn in self._engines(st):
            try:
                out = fn(run, st)
            except Exception:
                # 这个引擎这次没成功。偶尔一次异常（某段内容怪、网络抖动）不立刻判死；
                # 连续 2 次失败才冷却 90 秒，然后试下一个引擎。
                with self._lock:
                    n = self._fails.get(name, 0) + 1
                    self._fails[name] = n
                if n >= 2:
                    self._mark_dead(name, 90.0)
                continue
            with self._lock:
                self._fails[name] = 0
            out = re.sub(r"[。．]+$", "", str(out or "")).strip()
            got_reply = True
            if out and out.lower() != run.strip().lower() and re.search(r"[\u4e00-\u9fff]", out):
                self.last_engine = name
                with self._lock:
                    self._cache[key] = out
                    self._cache_dirty += 1
                return out
            # 结果无效（空、原样返回、没有中文）：试下一个引擎，不把引擎记死
        if got_reply:
            # 引擎确实回了话但内容不能用：这个片段本次会话不再反复问它
            with self._lock:
                self._bad.add(key)
        return None

    # ---------------------------------------------------------------- 主入口
    def translate_prompt(self, text: str, settings: dict, progress=None) -> tuple[str, dict]:
        """保留结构的翻译。返回 (译文, info)。info: engine / ok / translated / failed。"""
        info = {"engine": "", "ok": False, "translated": 0, "failed": 0, "timeout": False}
        if not text or not text.strip():
            return text, info
        st = settings or {}
        if not st.get("use_translation", True):
            info["engine"] = "关闭"
            return text, info
        started = time.time()
        masks: list[str] = []

        def _mask(m):
            masks.append(m.group(0))
            return f"\x00{len(masks) - 1}\x00"

        work = _MASK_RE.sub(_mask, text)

        pieces: list[tuple[int, int, str]] = []
        for m in _RUN_RE.finditer(work):
            run = m.group(0)
            if not re.search(r"[A-Za-z]", run):
                continue
            pieces.append((m.start(), m.end(), run))

        out = work
        changed = 0
        failed = 0
        engines_used: set[str] = set()
        # 从后往前替换，位置不会乱
        for start, end, run in reversed(pieces):
            if time.time() - started > 45:      # 整体超时：剩下的保持英文
                info["timeout"] = True
                failed += 1
                continue
            zh, full = self._dict_lookup(run)
            if full:
                out = out[:start] + zh + out[end:]
                changed += 1
                continue
            got = self._translate_run(run, st)
            if got:
                engines_used.add(self.last_engine)
                out = out[:start] + got + out[end:]
                changed += 1
            else:
                failed += 1
                if full:
                    out = out[:start] + zh + out[end:]
                # 否则保留英文
            if progress:
                try:
                    progress(run, got)
                except Exception:
                    pass
        out = _PH_RE.sub(lambda m: masks[int(m.group(1))], out)
        info["translated"] = changed
        info["failed"] = failed
        if changed and not failed:
            info["ok"] = True
        elif changed:
            info["ok"] = True
        info["engine"] = ", ".join(sorted(engines_used)) or ("词典" if changed else "")
        with self._lock:
            if self._cache_dirty >= 5:
                self._save_cache()
        return out, info

    def flush(self):
        with self._lock:
            if self._cache_dirty:
                self._save_cache()


_translator: Translator | None = None
_translator_lock = threading.Lock()


def get_translator() -> Translator:
    global _translator
    with _translator_lock:
        if _translator is None:
            _translator = Translator()
        return _translator
