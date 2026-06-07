"""Sub-scenario variants for dynamic realtime openings."""

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class ScenarioVariant:
    id: str
    label_en: str
    label_zh: str
    setting: str
    setting_zh: str


SCENARIO_VARIANTS: dict[str, list[ScenarioVariant]] = {
    "ordering": [
        ScenarioVariant(
            "cafe",
            "Sunny Cafe",
            "咖啡厅",
            "a cozy neighborhood cafe serving coffee, pastries, and light meals",
            "一家温馨的社区咖啡厅，提供咖啡、甜点和轻食。你可以点饮品或简餐。",
        ),
        ScenarioVariant(
            "cantonese",
            "Golden Lotus Cantonese Restaurant",
            "粤菜馆",
            "a Cantonese restaurant known for dim sum, roast duck, and seafood",
            "一家粤菜馆，以点心、烧鸭和海鲜见长。你可以点早茶或正餐。",
        ),
        ScenarioVariant(
            "italian",
            "Bella Pasta Trattoria",
            "意大利餐厅",
            "a casual Italian trattoria with pasta, pizza, and house wine",
            "一家休闲意大利小馆，有意面、披萨和佐餐酒。适合练习点餐与推荐菜。",
        ),
        ScenarioVariant(
            "steakhouse",
            "Prime & Flame Steakhouse",
            "牛排馆",
            "an upscale steakhouse with grilled steaks, sides, and cocktails",
            "一家高档牛排馆，主打牛排、配菜和鸡尾酒。可询问熟度与配菜。",
        ),
        ScenarioVariant(
            "sushi",
            "Harbor Sushi Bar",
            "寿司吧",
            "a Japanese sushi bar with nigiri, rolls, and miso soup",
            "一家日式寿司吧，有握寿司、卷寿司和味噌汤。可点套餐或单点。",
        ),
    ],
    "interview": [
        ScenarioVariant(
            "tech_startup",
            "NovaTech Startup",
            "科技创业公司",
            "a fast-growing tech startup hiring engineers",
            "一家快速成长的科技创业公司，正在招聘工程师。请用英语回答面试问题。",
        ),
        ScenarioVariant(
            "finance",
            "Harbor Finance Group",
            "金融公司",
            "a mid-size finance firm hiring analysts",
            "一家中型金融公司，招聘分析师。请展示你的经历与动机。",
        ),
        ScenarioVariant(
            "retail",
            "UrbanStyle Retail",
            "零售企业",
            "a retail company hiring store and operations staff",
            "一家零售企业，招聘门店与运营岗位。可结合服务客户经历回答。",
        ),
        ScenarioVariant(
            "remote_first",
            "CloudWorks (Remote)",
            "远程优先公司",
            "a remote-first SaaS company hiring globally",
            "一家远程优先的 SaaS 公司，面向全球招聘。可谈远程协作与自驱力。",
        ),
    ],
    "meeting": [
        ScenarioVariant(
            "sprint_review",
            "Sprint Review",
            "迭代复盘会",
            "a weekly sprint review with the product team",
            "与产品团队的每周迭代复盘会。请汇报本周完成项与未完成项。",
        ),
        ScenarioVariant(
            "client_sync",
            "Client Sync",
            "客户同步会",
            "a short sync with an important client account",
            "与重要客户的短同步会。请说明交付进度与风险。",
        ),
        ScenarioVariant(
            "incident_review",
            "Incident Postmortem",
            "故障复盘会",
            "a blameless postmortem after a production incident",
            "一次生产故障的无责复盘会。请说明经过、原因与改进措施。",
        ),
        ScenarioVariant(
            "planning",
            "Quarterly Planning",
            "季度规划会",
            "a quarterly planning session for the engineering team",
            "工程团队季度规划会。请说明下季度优先级与资源需求。",
        ),
    ],
}


def pick_variant(scenario_id: str, rng: random.Random | None = None) -> ScenarioVariant | None:
    variants = SCENARIO_VARIANTS.get(scenario_id)
    if not variants:
        return None
    picker = rng or random
    return picker.choice(variants)


def get_variant(scenario_id: str, variant_id: str) -> ScenarioVariant | None:
    for variant in SCENARIO_VARIANTS.get(scenario_id, []):
        if variant.id == variant_id:
            return variant
    return None
