from __future__ import annotations

GENERIC_KNOWLEDGE_POINTS = ["核心概念", "学习方法", "复习策略"]


def _single(stem: str, options: list[tuple[str, str]], answer: str, explanation: str, kp: str) -> dict:
    return {
        "type": "single",
        "stem": stem,
        "options": [{"key": key, "text": text} for key, text in options],
        "answer": answer,
        "explanation": explanation,
        "knowledge_point": kp,
    }


def _judge(stem: str, answer: bool, explanation: str, kp: str) -> dict:
    return {
        "type": "judge",
        "stem": stem,
        "options": [
            {"key": "A", "text": "正确"},
            {"key": "B", "text": "错误"},
        ],
        "answer": answer,
        "explanation": explanation,
        "knowledge_point": kp,
    }


def _tcp_questions() -> list[dict]:
    kp_flow = "三次握手流程"
    kp_flag = "标志位"
    kp_seq = "序列号与确认号"
    kp_state = "连接状态"
    return [
        _single(
            "TCP 三次握手中，客户端发送的第一个报文段的标志位是？",
            [("A", "ACK"), ("B", "SYN"), ("C", "FIN"), ("D", "RST")],
            "B",
            "第一次握手客户端发送 SYN=1 并携带初始序列号，表示请求建立连接。ACK 要到第二次握手才出现，别把确认提前。",
            kp_flow,
        ),
        _single(
            "第二次握手中，服务端的确认号等于？",
            [
                ("A", "客户端的初始序列号"),
                ("B", "服务端的初始序列号"),
                ("C", "客户端序列号 + 1"),
                ("D", "随机生成的序号"),
            ],
            "C",
            "确认号表示期望收到的下一个字节序号，因此第二次握手的确认号等于客户端初始序列号加一。SYN 会消耗一个序号。",
            kp_seq,
        ),
        _judge(
            "TCP 三次握手的第二次握手报文同时包含 SYN 和 ACK 标志位。",
            True,
            "第二次握手服务端同时设置 SYN 和 ACK：SYN 用于同步自己的初始序列号，ACK 用于确认客户端的 SYN。",
            kp_flag,
        ),
        _single(
            "TCP 建立连接需要经历几次握手？",
            [("A", "1 次"), ("B", "2 次"), ("C", "3 次"), ("D", "4 次")],
            "C",
            "TCP 建立连接需要三次握手：客户端发送 SYN、服务端回复 SYN+ACK、客户端再发送 ACK，连接才建立。",
            kp_flow,
        ),
        _judge(
            "三次握手的目的是确认双方的收发能力都正常。",
            True,
            "三次握手让双方都确认了对方的发送能力和接收能力正常，同时交换并确认各自的初始序列号。",
            kp_flow,
        ),
        _single(
            "下列哪个标志位用于请求建立连接？",
            [("A", "FIN"), ("B", "RST"), ("C", "SYN"), ("D", "PSH")],
            "C",
            "SYN 是同步序列号标志位，用于请求建立连接；FIN 用于断开连接，RST 用于重置连接，PSH 用于提示尽快交付。",
            kp_flag,
        ),
        _single(
            "客户端发送 SYN 报文后进入的状态是？",
            [("A", "ESTABLISHED"), ("B", "SYN_SENT"), ("C", "LISTEN"), ("D", "CLOSE_WAIT")],
            "B",
            "客户端发送 SYN 后进入 SYN_SENT 状态，等待服务端返回 SYN+ACK；收到后回复 ACK 并进入 ESTABLISHED。",
            kp_state,
        ),
        _judge(
            "三次握手完成后，连接进入 ESTABLISHED 状态。",
            True,
            "三次握手完成后双方进入 ESTABLISHED 状态，可以开始双向传输数据；关闭连接则需要四次挥手。",
            kp_state,
        ),
        _single(
            "第三次握手的主要作用是？",
            [
                ("A", "客户端确认服务端的 SYN 与自己的能力"),
                ("B", "断开连接"),
                ("C", "重新同步时钟"),
                ("D", "查询路由"),
            ],
            "A",
            "第三次握手让客户端确认服务端既收到了自己的 SYN，也同意建立连接，同时确认服务端的初始序列号。",
            kp_flow,
        ),
        _judge(
            "SYN 报文会消耗一个序列号。",
            True,
            "SYN 标志位会消耗一个序列号，因此确认号需要加一；这也是序列号计算题最常见的易错点。",
            kp_seq,
        ),
    ]


def _generic_questions(topic: str) -> list[dict]:
    kp_concept, kp_method, kp_review = GENERIC_KNOWLEDGE_POINTS
    return [
        _single(
            f"学习「{topic}」时，下列哪种做法最有助于建立整体认知？",
            [
                ("A", "先梳理核心概念与知识框架"),
                ("B", "只背零散结论"),
                ("C", "跳过基础直接做难题"),
                ("D", "只看标题"),
            ],
            "A",
            "先梳理核心概念与知识框架，能把零散信息组织成结构，后续记忆和迁移都会更轻松，也更不容易混淆细节。",
            kp_concept,
        ),
        _judge(
            f"学习「{topic}」时，先理解核心概念再记忆细节通常更有效。",
            True,
            "理解核心概念后再记细节，能把新知识挂到已有结构上，记忆更牢，也更容易在题目变形时做出正确判断。",
            kp_concept,
        ),
        _single(
            f"关于「{topic}」的练习，哪种反馈最有价值？",
            [
                ("A", "只看对错"),
                ("B", "理解错误原因并修正"),
                ("C", "立刻换主题"),
                ("D", "反复猜答案"),
            ],
            "B",
            "练习的价值主要来自错误反馈：找到错误原因并修正，才能补上真正的盲区；只看对错或反复猜答案都容易原地踏步。",
            kp_method,
        ),
        _judge(
            f"「{topic}」的知识点之间通常是完全孤立、没有联系的。",
            False,
            "知识点之间往往存在因果、层级或流程联系。主动建立联系能减少死记硬背，也更符合真实问题中的综合运用场景。",
            kp_concept,
        ),
        _single(
            f"复习「{topic}」时，较合理的间隔安排是？",
            [
                ("A", "学完立刻反复十遍"),
                ("B", "隔一天、三天、七天分别复习"),
                ("C", "只在考试前看一次"),
                ("D", "永远不再复习"),
            ],
            "B",
            "间隔复习符合遗忘曲线：在快要忘记时再复习一次，记忆保持时间会更长。一次性反复十遍不如多次分散复习有效。",
            kp_review,
        ),
        _judge(
            f"用自己的话复述「{topic}」的核心概念，可以帮助检验是否真正理解。",
            True,
            "能用自己的话讲清楚，说明已经完成理解和重组；如果只能照读原文，往往意味着还没有真正掌握概念之间的联系。",
            kp_method,
        ),
        _single(
            f"遇到「{topic}」中不理解的概念时，优先应该？",
            [
                ("A", "直接跳过"),
                ("B", "查权威资料并做小测"),
                ("C", "背下所有原文"),
                ("D", "换一个无关主题"),
            ],
            "B",
            "查权威资料能获得准确解释，做小测则能检验是否真的理解。跳过会积累盲区，死背原文则难以应对变形题目。",
            kp_method,
        ),
        _judge(
            f"把「{topic}」讲给别人听，是一种有效的主动学习方法。",
            True,
            "讲解会迫使你组织逻辑、暴露理解漏洞，并接受对方追问。相比被动阅读，主动输出更能发现并修补知识盲区。",
            kp_method,
        ),
        _single(
            f"为「{topic}」制定复习计划时，最应该优先安排什么？",
            [
                ("A", "已经非常熟练的内容"),
                ("B", "暴露过错误的薄弱点"),
                ("C", "与主题无关的内容"),
                ("D", "只复习标题"),
            ],
            "B",
            "复习时间有限时，应优先投入暴露过错误的薄弱点，因为那里的提升空间最大；熟练内容只需少量巩固即可维持。",
            kp_review,
        ),
        _judge(
            f"学完「{topic}」后做一次小测，比只看一遍资料更能发现盲区。",
            True,
            "小测会强迫你从记忆中提取信息，能暴露似懂非懂的地方；只看资料容易产生已经掌握的错觉，实际提取时才发现问题。",
            kp_review,
        ),
    ]


def build_mock_quiz(topic: str, count: int) -> dict:
    key = topic.lower().replace(" ", "")
    if "tcp" in key or "三次握手" in key:
        questions = _tcp_questions()
    else:
        questions = _generic_questions(topic)

    selected = questions[:count]
    points: list[str] = []
    for question in selected:
        if question["knowledge_point"] not in points:
            points.append(question["knowledge_point"])
    for name in GENERIC_KNOWLEDGE_POINTS:
        if len(points) >= 3:
            break
        if name not in points:
            points.append(name)

    return {
        "title": f"{topic[:24]}闯关",
        "knowledge_points": [{"name": name} for name in points[:5]],
        "questions": selected,
    }


def build_mock_report_copy(topic: str) -> dict:
    return {
        "summary": f"你已完成「{topic}」的闯关，主流程掌握较好，建议把暴露出的薄弱点再复习一遍。",
        "weak_points": [],
        "mistake_diagnosis": [],
        "next_steps": [
            f"复习「{topic}」中答错的知识点",
            "隔天再测一次，确认薄弱点是否补上",
        ],
    }
