"""Rebuild a sparse nearest-centroid intent classifier. Synthetic text only."""
import json,re
from collections import Counter
from pathlib import Path

# Short training phrases, no card identifiers or user data.
TRAIN={
 'agency':'让我做主|路线我选|不愿被安排|讨厌别人擅自决定|别替我拿主意|我来决定去哪儿|不能自己选目的地|排斥由别人决定|没问过我就替我选|自主安排出行|无权挑选去处|讨厌行程被包办|反感别人代为选择|出行决定权归我|不让别人干涉选择',
 'typing':'古董打字机|老式打字设备|色带沾墨|键帽敲打纸张|打字机的色带|按键敲出铅字|机械文字录入|墨迹落在纸面|色带式印字机|字锤撞击白纸|敲字机维修|纸上敲印|键盘上的油墨|用打字机印信|机械式打字',
 'binding':'书脊吃图|装订处裁切|跨页画面残缺|图片被折缝遮住|书本中缝切掉图案|书脊边缘的图片|跨页图案截断|画册印刷留白|装订吞掉插图|摊开图册接缝缺失|书脊附近图像丢失|装帧跨页|画册中间被切去|书页内缘的图案|胶装遮掉照片',
 'exit':'舞蹈室侧门|跳舞教室旁门|练舞房出口|舞厅边门|舞室小门松动|排练房小门关不牢|舞室旁门关严|练功房侧门关紧|舞房边门推紧|舞室侧边出口|排练厅小门难关|舞室边门卡住',
 'quiet':'写作需要安静|专心创作时静音|写文章时不要打扰|写书关掉通知|写稿免打扰|创作期间不收消息|专注码字|写小说勿扰|落笔后不想分心|伏案写稿屏蔽消息|写东西时请安静|闭关创作',
 'arrival':'到家报平安|晚归发个消息|到了告诉我|夜班后回家报个信|安全抵达住处|深夜到家说一声|回到家记得告知|晚班结束确认到家|到家联系|到家发消息',
 'other':'委托你规划行程|你来替我做主|让我听你的安排|我想让你决定|希望你来做主|让你决定行程|我让你帮忙安排|大门怎么打开|舞室预约时间|舞蹈教室预约|舞室开放时间|舞室关门时间|请代我安排行程|喜欢被照顾|你做主吧|你决定路线|你安排吧|键盘轴体|机械键盘维修|电脑输入法|屏幕破裂|图片加载失败|书本售价|画册封面|排练室正门|教室大门关闭|舞蹈班放假|几时关门|订票价格|天气预报|写代码|创作故事|打字速度|打字练习|油墨价格|小说人物|书店位置|书架两边|打印机墨盒|回家路线|饭店安排|写作技巧|自由落体|机场抵达时间|游戏键盘|画册价格|胶带怎么用|书脊疼痛'
}
def build():
    weights={}
    for label,lines in TRAIN.items():
        counts=Counter()
        for text in lines.split('|'):
            counts.update(set(text))
            counts.update({text[i:i+2] for i in range(len(text)-1)})
        weights[label]=dict(counts)
    return json.dumps(weights,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n'
if __name__=='__main__':
    Path(__file__).with_name('dieshi_trial').joinpath('centroids.json').write_bytes(build().encode())
