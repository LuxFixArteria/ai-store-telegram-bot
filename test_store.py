import main as m
db=m.connect(":memory:")
m.register(db,1,"")
m.register(db,2,"/start ref_1")
m.register(db,2,"/start ref_2")
assert "друзей: 1" in m.page(db,1,"ref","demo")[0]
for lang in ["ru","en"]:
    m.page(db,1,lang,"demo")
    body,keys=m.page(db,1,"home","demo")
    assert [len(row) for row in keys]==[1,2,2,1,1,1,1]
    for row in keys:
        for b in row:
            assert m.page(db,1,b["callback_data"],"demo")[0]
assert "USDT" in m.page(db,1,"USDT","demo")[0]
calls=[]
m.call=lambda method,**kw:calls.append(method)
msg={"from":{"id":1},"chat":{"id":1,"type":"private"},"message_id":5,"text":"/start"}
m.handle(db,{"message":msg},"demo")
m.handle(db,{"callback_query":{"from":{"id":1},"id":"a","message":msg,"data":"shop"}},"demo")
assert calls==["sendMessage","answerCallbackQuery","editMessageText"]
print("PASS")
for lang in ("ru","en"):
    m.page(db,1,lang,"demo")
    _,keys=m.page(db,1,"shop","demo")
    assert keys[0][0]["url"].endswith("85948333")
    assert keys[1][0]["url"].endswith("85948340")
    assert m.page(db,1,keys[2][0]["callback_data"],"demo")[1][0][0]["url"]==m.SHOP
    assert m.page(db,1,"stars:plus","demo")[1][0][0]["url"]==keys[0][0]["url"]
print("PASS: FunPay catalog and legacy buttons")
