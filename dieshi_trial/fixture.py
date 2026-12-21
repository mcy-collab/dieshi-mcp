"""Fictional test data only. No real user names or conversation records."""
def seed(db):
    examples=[
      ('试卷中的曲名为《雨巷八号》。','车载音乐，那首歌','music',''),
      ('穿搭练习选择松绿色外套。','穿衣建议，外套','weather',''),
      ('本例规定红线相邻端点必须重合。','红线，端点','line',''),
      ('还应滚动回看，检查连续性。','滚动回看','custom',''),
      ('虚构项目在 2030-04-02 安排额度重置，执行时刻未知。','额度，重置','quota','2030-04-02')]
    if db.scope=='private':examples.append(('工程间隙可以轻松回答，正式汇报仍保持简明。','语气示范','tone',''))
    ids=[]
    for note,t,topic,dt in examples:
        r=db.add(note,t,topic,dt,'fixture')
        db.manage('approve',r['id'],r['rev'])
        ids.append(r['id'])
    db.link(ids[2],2,ids[3],2)
