"""Shared constants for BOSS resume screening."""

# ========== 应用版本（与 Windows 2.27 线脱离） ==========
APP_VERSION = "2.28.0-macos-crossplatform"
APP_LINE = "macos-crossplatform"
APP_LINE_BASELINE = "2.27-backend"

# ========== 评分模型参数 ==========
SCORE_BASE = 25                    # 基础分
SCORE_SKILL_MAX = 50               # 技能匹配上限
SCORE_EXP_MAX = 15                 # 经验超额上限
SCORE_EXP_MULTIPLIER = 3           # 每超出一年经验的加分
SCORE_EDU_MAX = 10                 # 学历加分上限

# 学历加分档位（博士=10, 985硕士=9, 普通硕士=7, 985本科=6, 普通本科=3）
SCORE_EDU_DOCTOR = 10
SCORE_EDU_MASTER_985 = 9
SCORE_EDU_MASTER = 7
SCORE_EDU_BACHELOR_985 = 6
SCORE_EDU_BACHELOR = 3

# ========== 评分阈值 ==========
SCORE_THRESHOLD_PASS = 55          # 通过筛选（待定及以上）
SCORE_THRESHOLD_RECOMMEND = 65     # 推荐
SCORE_THRESHOLD_STRONG = 75        # 强烈推荐

# ========== 非统招学历关键词 ==========
NON_REGULAR_EDU = [
    "自考", "成教", "函授", "夜大", "网络教育", "继续教育", "非统招",
    "专升本", "电大", "远程教育", "成人高考", "成人教育", "脱产", "业余",
]

# ========== 中文数字映射 ==========
CHINESE_NUMERALS = {
    '零': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4,
    '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
}

# ========== 滚动与扫描参数 ==========
SCROLL_PX = 800                    # 每次滚动像素
DOM_SCROLL_DELAY_CENTER = 2.75     # DOM 扫描滚动间隔中心值（秒），默认约 1.5-4 秒
DOM_SCROLL_DELAY_SPREAD = 2.5      # DOM 扫描滚动间隔随机抖动范围（秒）
DOM_SCROLL_BATCH_MIN = 5           # DOM 扫描长暂停最小滚动轮数
DOM_SCROLL_BATCH_MAX = 10          # DOM 扫描长暂停最大滚动轮数
DOM_SCROLL_BATCH_PAUSE_CENTER = 11.5  # DOM 扫描长暂停中心值（秒），默认约 8-15 秒
DOM_SCROLL_BATCH_PAUSE_SPREAD = 7.0   # DOM 扫描长暂停随机抖动范围（秒）
MAX_SCROLL_SEARCH = 40             # 最大滚动搜索次数
MAX_ROUNDS_DEFAULT = 50            # 默认最大扫描轮数
EMPTY_ROUNDS_LIMIT = 5             # 连续无新候选人轮数上限
GREET_FAIL_LIMIT = 3               # 连续打招呼失败次数上限
GREET_UNCERTAIN_LIMIT = 2          # 连续发送结果待核实次数上限
CAPTCHA_MAX_WAIT = 300             # 验证码最大等待秒数（5 分钟）
CAPTCHA_CHECK_INTERVAL = 3         # 验证码检查间隔秒数
API_PAGE_DELAY_CENTER = 5.0        # API 分页直调间隔中心值（秒），默认约 3-7 秒
API_PAGE_DELAY_SPREAD = 4.0        # API 分页直调随机抖动范围（秒）
API_CANDIDATE_LIMIT_DEFAULT = 160  # API 结构化补全预算，默认最多补全 8 页
GREET_CONTEXT_CAPTURE_LIMIT = 15   # 打招呼上下文捕获上限
GREET_CONTEXT_MIN_SCORE = SCORE_THRESHOLD_RECOMMEND  # 打招呼上下文捕获最低推荐分
GREET_CONTEXT_DELAY_CENTER = 4.0   # 打招呼上下文捕获单人间隔中心值（秒），默认约 3-5 秒
GREET_CONTEXT_DELAY_SPREAD = 2.0   # 打招呼上下文捕获单人间隔随机抖动范围（秒）
GREET_CONTEXT_BATCH_SIZE = 3       # 打招呼上下文捕获批次大小
GREET_CONTEXT_BATCH_PAUSE_CENTER = 8.0  # 打招呼上下文捕获批次暂停中心值（秒），默认约 6-10 秒
GREET_CONTEXT_BATCH_PAUSE_SPREAD = 4.0  # 打招呼上下文捕获批次暂停随机抖动范围（秒）
AUTO_GREET_RUN_LIMIT = 50          # 单次自动打招呼人数上限
DAILY_GREET_GLOBAL_LIMIT = 60      # 全岗位当日打招呼总上限
DEFAULT_GREETING_MESSAGE = (
    "您好，我是园区书味苑培训的，目前在招聘教师，看你的简历蛮符合的，"
    "方便发份详细的简历过来吗？"
)
DEFAULT_GREETING_MESSAGE_2 = ""  # 可选第二条招呼语，空表示不发送
GREET_DELAY_CENTER = 5.5           # 自动打招呼单人间隔中心值（秒）
GREET_DELAY_SPREAD = 3.0           # 自动打招呼单人间隔随机抖动范围（秒）
GREET_BATCH_SIZE = 10              # 自动打招呼批次大小
GREET_BATCH_PAUSE_CENTER = 5.5     # 自动打招呼批次暂停中心值（秒），默认约 3-8 秒
GREET_BATCH_PAUSE_SPREAD = 5.0     # 自动打招呼批次暂停随机抖动范围（秒）
# 筛完后是否默认询问“现在打招呼”（岗位可覆盖 offer_greet_after_scan）
OFFER_GREET_AFTER_SCAN_DEFAULT = True

# ========== 岗位配置可选硬条件 / 技术条件预设（兼容旧配置，新流程不再作为硬筛主入口）==========
# 勾选写入 required_conditions；也可自定义输入任意文本。
REQUIRED_CONDITION_PRESETS = [
    "有教师资格证",
    "统招本科",
    "本科及以上学历",
    "全日制",
    "相关专业（汉语言/英语/数学/物理）",
    "工作经验≥1年",
    "专科+多证书",
    "双证齐全",
]
TECH_CONDITION_PRESETS = [
    "托管经验",
    "带班经验",
    "小学奥数",
    "英语辅导",
    "数学辅导",
    "语文辅导",
    "物理辅导",
    "初中数学",
]

# ========== 模型二次选择：预制提示词 ==========
# 硬筛只保留 edu/min_exp/max_age/gender/work_location/salary；软标准写进提示词给 AI。
DEFAULT_AI_SELECTION_PROMPT = (
    "你是苏州教育培训机构（托教/课程辅导）的招聘助手。"
    "第一轮已用硬条件筛过（学历、经验、年龄、性别、地点、薪资），你现在做第二轮精选。\n"
    "请通读候选人完整信息后判断是否值得沟通/约面。\n"
    "优先保留：有教师资格证；统招/全日制本科优先（专科但证书多、态度积极可放宽）；"
    "专业相关（幼师/汉语言/英语/数学/物理/法学/医学等）或有真实带班/托管/辅导经验；"
    "工作经历较连贯（单份工作尽量>1年）；表达清楚、简历用词正常；期望在苏州或可稳定到岗。\n"
    "谨慎/下调：频繁跳槽且无合理解释；明显跨行且无相关经验；简历空洞或话术夸张；"
    "期望城市不符且无说明；明确不愿来面或沟通成本极高。\n"
    "不确定时不要硬杀，可给较小调整并在 reason 写清顾虑。"
)

AI_SELECTION_PROMPT_PRESETS = [
    {
        "name": "托教老师（默认）",
        "prompt": (
            "岗位侧重托教老师（带上课/托管）。\n"
            + DEFAULT_AI_SELECTION_PROMPT
            + "\n额外：更看重耐心、带班/托管经验、能否稳定排班；有教师证加分；"
            "纯销售/纯行政且无一线带生经验可下调。"
        ),
    },
    {
        "name": "专业上课老师",
        "prompt": (
            "岗位侧重学科专业上课老师。\n"
            + DEFAULT_AI_SELECTION_PROMPT
            + "\n额外：科目相关专业或授课经验优先；能讲清自己带过的学段/科目；"
            "无学科背景且无授课痕迹的谨慎通过。"
        ),
    },
    {
        "name": "宽松沟通（多留人）",
        "prompt": (
            DEFAULT_AI_SELECTION_PROMPT
            + "\n本轮策略偏宽松：硬条件已过的尽量保留沟通；仅对明显不符或高风险明显下调。"
        ),
    },
]

# 二轮 AI 阅读候选人信息的默认字符上限（尽量完整）
AI_CANDIDATE_FULL_MAX_CHARS = 12000

# ========== HTTP ==========
USER_AGENT = "BossResumeFilter/1.0"

# ========== LLM API 参数 ==========
LLM_MAX_TOKENS = 1024              # 最大返回 token 数，需容纳完整评估参数
LLM_TEMPERATURE = 0.3              # 采样温度（低 = 更确定）
LLM_CONNECT_TIMEOUT = 10              # AI 评估连接超时（秒，固定值）
LLM_READ_TIMEOUT_DEFAULT = 60         # AI 评估读取超时默认值（秒，非中转）
LLM_RELAY_READ_TIMEOUT_DEFAULT = 120  # 中转服务读取超时默认值（秒）
LLM_MAX_RETRIES = 3                # API 调用最大重试次数
LLM_MAX_WORKERS = 5                # AI 评估默认并发数
LLM_RELAY_MAX_WORKERS = 3          # 中转服务并发数，避免网关拥塞

# ========== BOSS 推荐页空状态标记 ==========
# 用于检测推荐牛人页面无候选人的情况
EMPTY_RECOMMEND_MARKS = (
    "暂无推荐",
    "暂无合适",
    "暂时没有",
    "没有更多",
)
# 更严格的空状态：未发布职位（仅 bossmaster 选择器健康检查使用）
EMPTY_RECOMMEND_NO_JOB_MARK = "您需要先发布职位，才能查看推荐牛人"

# ========== 城市列表 ==========
# 中国主要城市列表（按长度降序，优先匹配长名如"哈尔滨"）
MAJOR_CITIES = sorted([
    '北京', '上海', '广州', '深圳', '杭州', '南京', '成都', '武汉',
    '西安', '苏州', '重庆', '长沙', '合肥', '郑州', '天津', '济南',
    '青岛', '厦门', '福州', '珠海', '东莞', '无锡', '宁波', '大连',
    '沈阳', '昆明', '贵阳', '南宁', '海口', '南昌', '太原', '长春',
    '哈尔滨', '石家庄',
], key=len, reverse=True)
