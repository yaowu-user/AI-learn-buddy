export interface DailyQuote {
  text: string
  tag: string
}

/** 60 天为一个循环：每轮按种子洗牌，保证一轮内每天不重复。 */
export const QUOTE_CYCLE_DAYS = 60

const DAILY_QUOTES: DailyQuote[] = [
  { tag: '热血', text: '今天的你，就是逆袭剧本的第一页。' },
  { tag: '吐槽', text: '题不会自己变简单，但你会变强，这波不亏。' },
  { tag: '中二', text: '封印在课本里的知识，正在等你解除。' },
  { tag: '冷幽默', text: '脑子是个好东西，希望今天它记得带出门。' },
  { tag: '打气', text: '先答一题，万一蒙对了呢？' },
  { tag: '吐槽', text: '错题不是敌人，是你花钱都请不到的私教。' },
  { tag: '热血', text: '别小看这一关，主角都是从第一关开始练级的。' },
  { tag: '中二', text: '知识结界已展开，闯入者可以获得经验值。' },
  { tag: '冷幽默', text: '学习就像吃零食，一口一口，最后发现胖了——指知识。' },
  { tag: '打气', text: '今天不用变很厉害，比昨天多会一道题就行。' },
  { tag: '吐槽', text: '你和学霸的差距，可能只差一次「开始」。' },
  { tag: '热血', text: '翻过这道题，后面还有一整个宇宙。' },
  { tag: '中二', text: '命运的齿轮开始转动，第一颗螺丝叫知识点。' },
  { tag: '冷幽默', text: '只要学得够快，遗忘就追不上你。' },
  { tag: '打气', text: '慢慢来，比较快。' },
  { tag: '吐槽', text: '别跟题目大眼瞪小眼，它不会害臊的。' },
  { tag: '热血', text: '现在多流一滴汗，考试少流一滴泪。' },
  { tag: '中二', text: '这是属于你的修行副本，通关奖励叫「自信」。' },
  { tag: '冷幽默', text: '今天也是大脑健身房营业的一天。' },
  { tag: '打气', text: '你不需要准备好，你只需要开始。' },
  { tag: '吐槽', text: '知识不进脑子？换个姿势，再来一次。' },
  { tag: '热血', text: '每一道错题，都是未来的送分题。' },
  { tag: '中二', text: '集齐五个知识点，就能召唤及格线……不，是满分。' },
  { tag: '冷幽默', text: '别怕，题目也不知道答案在你脑子里。' },
  { tag: '打气', text: '今天的一小步，是期末的一大步。' },
  { tag: '吐槽', text: '学习这件事，开始了就赢了一半，另一半靠别放弃。' },
  { tag: '热血', text: '你不是在刷题，你是在给自己铺路。' },
  { tag: '中二', text: '翻开这本秘籍，你就是下一个传说。' },
  { tag: '冷幽默', text: '大脑正在加载中，请勿拔电源。' },
  { tag: '打气', text: '答对一题给自己鼓个掌，答错一题给解析鼓个掌。' },
  { tag: '吐槽', text: '题目：你看我干嘛？我：看你有点眼熟，错题本见。' },
  { tag: '热血', text: '别急，主角都是后面才发力的。' },
  { tag: '中二', text: '你的努力正在悄悄攒大招。' },
  { tag: '冷幽默', text: '学习不会辜负你，但会先考验你。' },
  { tag: '打气', text: '今天的状态：虽然不完美，但足够认真。' },
  { tag: '吐槽', text: '知识就像头发，掉了才知道珍贵。' },
  { tag: '热血', text: '现在开始永远不晚；再拖下去，就真晚了。' },
  { tag: '中二', text: '这道题的弱点只有一个：你还没认真看它。' },
  { tag: '冷幽默', text: '我不是学不会，我只是在给大脑热身。' },
  { tag: '打气', text: '每一次坚持，都在偷偷改写结局。' },
  { tag: '吐槽', text: '别担心，题目也有不会的时候——它只是不告诉你。' },
  { tag: '热血', text: '你的天花板，比你以为的高得多。' },
  { tag: '中二', text: '解锁今日成就：把「不可能」改成「我再试试」。' },
  { tag: '冷幽默', text: '今天的你比昨天多了一点知识，也少了一点头发。' },
  { tag: '打气', text: '不用一鸣惊人，先做到今天不缺席。' },
  { tag: '吐槽', text: '错题本说：欢迎常来，但最好别来。' },
  { tag: '热血', text: '你现在吃的苦，会变成以后吹牛的资本。' },
  { tag: '中二', text: '知识的力量正在注入体内，请保持姿势。' },
  { tag: '冷幽默', text: '世界那么大，先做完这道题再去看看。' },
  { tag: '打气', text: '你认真起来的样子，连题目都有点紧张。' },
  { tag: '吐槽', text: '学霸不是天生的，是被题目追着跑出来的。' },
  { tag: '热血', text: '别停，风会记得你奔跑的方向。' },
  { tag: '中二', text: '这一关的 BOSS 叫「懒癌」，你已自动获得抗性。' },
  { tag: '冷幽默', text: '今日份的努力已到账，请注意查收。' },
  { tag: '打气', text: '就算慢一点，也别原地踏步。' },
  { tag: '吐槽', text: '你不是记不住，你只是和它还不够熟。' },
  { tag: '热血', text: '再坚持一下，答案就在下一页。' },
  { tag: '中二', text: '命运的骰子已经掷出，这次点数由你决定。' },
  { tag: '冷幽默', text: '学习使我快乐——主要是学完之后快乐。' },
  { tag: '打气', text: '今天的你，值得一个「还不错」。' },
  { tag: '吐槽', text: '题目再难，也难不过早八起床。' },
  { tag: '热血', text: '一步一步来，你也能走到别人仰望的地方。' },
  { tag: '中二', text: '知识封印松动，第一缕光已经照进来了。' },
  { tag: '冷幽默', text: '脑袋空空不可怕，可怕的是空着还不装。' },
  { tag: '打气', text: '别怕答错，解析才是这关的真正奖励。' },
  { tag: '吐槽', text: '你和满分之间，隔着一个「再检查一遍」。' },
  { tag: '热血', text: '每一次开始，都是对放弃的一次反击。' },
  { tag: '中二', text: '此刻的你，正在成为更厉害版本的自己。' },
  { tag: '冷幽默', text: '今日学习进度：已打开页面，胜利在望。' },
  { tag: '打气', text: '不用跟别人比，跟昨天的自己比就行。' },
  { tag: '吐槽', text: '知识点：你终于来了，我都快被你忘了。' },
  { tag: '热血', text: '这一页翻过去，就是新的剧情。' },
]

const SIGNIN_QUOTES = [
  '签到成功！金币 +{coins}，今天的你已经比昨天更富一点点。',
  '叮！签到打卡完成，努力值 +1，头发 -0（暂时）。',
  '今日份的坚持已入库，请继续保持，别让日历看笑话。',
  '又见面了，连续签到第 {streak} 天，主角光环正在加载。',
  '签到成功！你这种风雨无阻的精神，漫画主角看了都点头。',
  '打卡！不是所有英雄都披斗篷，有些人只是准时签到。',
  '金币到账的声音，比闹钟好听一万倍。',
  '签到完成，今日成就：战胜了床和拖延症。',
  '你来了，签到榜都亮了一下。',
  '连续签到第 {streak} 天，稳住，我们能赢。',
  '签到成功！小小的坚持，正在偷偷攒成大大的运气。',
  '今天的你，配得上一句「干得漂亮」。',
  '打卡成功，金币 +{coins}，快乐 +100。',
  '又坚持了一天，你比自己想象中更能扛。',
  '签到这件事，你认真起来真有点帅。',
  '叮咚！努力已签收，请继续发光。',
  '别小看这一天，剧情就是靠每天一点点推进的。',
  '签到成功，今天的幸运值已充值。',
  '坚持第 {streak} 天，你已经赢过昨天那个想偷懒的自己。',
  '打卡！你的自律正在悄悄长肌肉。',
  '金币已入袋，接下来请继续做闪闪发光的自己。',
  '签到成功，今日份的仪式感完成。',
  '这份坚持很酷，酷到值得给自己加个鸡腿。',
  '第 {streak} 天打卡，稳住节奏，别让连击断掉。',
  '今天也来了，给你颁一个「说到做到」小勋章。',
  '签到成功，宇宙已经收到你的努力信号。',
  '你负责坚持，金币负责变多，分工明确。',
  '打卡完成，今日的你和理想中的你又近了一点。',
  '连续第 {streak} 天，了不起的不是数字，是没放弃。',
  '签到成功！明天同一时间，继续等你登场。',
]

function mulberry32(seed: number) {
  let state = seed >>> 0
  return function random() {
    state = (state + 0x6d2b79f5) >>> 0
    let value = state
    value = Math.imul(value ^ (value >>> 15), value | 1)
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61)
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296
  }
}

function shuffle<T>(items: T[], seed: number): T[] {
  const random = mulberry32(seed)
  const copy = items.slice()
  for (let index = copy.length - 1; index > 0; index -= 1) {
    const target = Math.floor(random() * (index + 1))
    const temp = copy[index]
    copy[index] = copy[target]
    copy[target] = temp
  }
  return copy
}

/**
 * 今日鼓励语：以 60 天为周期，每轮重新洗牌，
 * 同一轮内每天取不同条目，两个月后顺序自然变化。
 */
export function getDailyQuote(date = new Date()): DailyQuote {
  const localMidnight = new Date(
    date.getFullYear(),
    date.getMonth(),
    date.getDate(),
  ).getTime()
  const epochDay = Math.floor(localMidnight / 86_400_000)
  const cycle = Math.floor(epochDay / QUOTE_CYCLE_DAYS)
  const dayInCycle =
    ((epochDay % QUOTE_CYCLE_DAYS) + QUOTE_CYCLE_DAYS) % QUOTE_CYCLE_DAYS
  const order = shuffle(DAILY_QUOTES, cycle * 9973 + 17)
  return order[dayInCycle % order.length]
}

export function getSigninQuote(streak: number, reward: number): string {
  const template = SIGNIN_QUOTES[Math.floor(Math.random() * SIGNIN_QUOTES.length)]
  return template
    .replace('{streak}', String(streak))
    .replace('{coins}', String(reward))
}
