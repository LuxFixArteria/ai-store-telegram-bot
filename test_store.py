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
for sku,price in zip(m.PRODUCTS,[250,320,70]):
    body,buttons=m.page(db,1,"item:"+sku,"demo")
    assert str(price)+" ₽" in body
    data=buttons[0][0]["callback_data"]
    assert data=="stars:"+sku
    m.handle(db,{"callback_query":{"from":{"id":1},"id":"a","message":msg,"data":data}},"demo")
    assert calls[-1]=="answerCallbackQuery"
    inv=m.stars_invoice(1,sku,10,5)
    assert inv["currency"]=="XTR" and inv["prices"][0]["amount"]==10
assert "sendInvoice" not in calls
m.call=lambda method,**kw:calls.append((method,kw))
m.handle(db,{"pre_checkout_query":{"id":"test"}},"demo")
assert calls[-1][0]=="answerPreCheckoutQuery" and calls[-1][1]["ok"] is False
print("PASS: Stars disabled")
