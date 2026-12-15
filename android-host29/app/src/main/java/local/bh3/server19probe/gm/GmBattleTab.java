package local.bh3.server19probe.gm;

import android.app.AlertDialog;
import android.graphics.drawable.GradientDrawable;
import android.view.*;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.*;

final class GmBattleTab {
    final LinearLayout view;
    private final GmUi ui;
    private final GmData data;
    private final GmArtwork art;
    private final FrameLayout content;
    private final TextView[] tabs=new TextView[3];
    private final TextView locked;
    private final View abyss, arena, weekday;
    private int mode;
    GmBattleTab(GmUi ui,GmData data,GmArtwork art) {
        this.ui=ui; this.data=data; this.art=art;
        view=ui.col(); ui.pad(view,10);
        LinearLayout bar=ui.row(); ui.add(view,bar,-1,26); ui.gap(view,8);
        tabs[0]=ui.button("深渊",()->select(0));
        tabs[1]=ui.button("记忆战场",()->select(1));
        tabs[2]=ui.button("材料与周常",()->select(2));
        ui.add(bar,tabs[0],-2,25); ui.gap(bar,3); ui.add(bar,tabs[1],-2,25); ui.gap(bar,3); ui.add(bar,tabs[2],-2,25);
        content=new FrameLayout(ui.activity); ui.weight(view,content,1);
        abyss=new Abyss().view; arena=new Arena().view; weekday=new Weekday().view;
        locked=ui.label("",14,GmUi.DIM); locked.setGravity(Gravity.CENTER);
        for(View v:new View[]{abyss,arena,weekday,locked}) content.addView(v,new FrameLayout.LayoutParams(-1,-1));
        data.observers.add(()->select(mode));
        select(0);
    }

    private void select(int index) {
        mode=index;
        boolean loaded=data.section("gameplay").has("effective_begin");
        abyss.setVisibility(loaded&&index==0?View.VISIBLE:View.GONE);
        arena.setVisibility(loaded&&index==1?View.VISIBLE:View.GONE);
        weekday.setVisibility(loaded&&index==2?View.VISIBLE:View.GONE);
        locked.setVisibility(!loaded?View.VISIBLE:View.GONE);
        locked.setText("正在读取深渊与战场");
        for(int i=0;i<tabs.length;i++) ui.style(tabs[i],i==index);
    }

    private final class Abyss {
        final LinearLayout view, tierBox;
        final TextView summary, choice, records, reselect, modeHint;
        final TextView[] modes=new TextView[3];
        final String[] keys={"standard","light","peace"};
        Abyss() {
            view=ui.col();
            LinearLayout card=ui.card(10); ui.weight(view,card,1);
            LinearLayout split=ui.row(); split.setGravity(Gravity.TOP); ui.weight(card,split,1);

            LinearLayout leftHost=ui.col(); ui.weight(split,leftHost,1);
            LinearLayout left=ui.col(); ui.scroll(leftHost,left);
            ui.add(left,ui.title("无尽深渊（老深渊）"),-1,22);
            summary=ui.label("读取中...",11,0xff6ce9b6); summary.setLineSpacing(0,1.2f);
            ui.add(left,summary,-1,-2);
            ui.gap(left,8);
            ui.add(left,ui.label("切换段位（组别）：",11,GmUi.DIM),-1,18);
            ui.gap(left,2);
            tierBox=ui.col(); ui.add(left,tierBox,-1,-2);
            ui.gap(left,8);
            ui.add(left,ui.label("深渊温度覆盖：",11,GmUi.DIM),-1,18);
            ui.gap(left,2);
            LinearLayout tempRow1=ui.row(); ui.add(left,tempRow1,-1,26);
            ui.weight(tempRow1,ui.button("默认温度",()->gameplay("temperature",JSONObject.NULL)),1);
            ui.gap(tempRow1,4);
            ui.weight(tempRow1,ui.button("30°C",()->gameplay("temperature",30)),1);
            ui.gap(tempRow1,4);
            ui.weight(tempRow1,ui.button("80°C",()->gameplay("temperature",80)),1);
            ui.gap(left,4);
            LinearLayout tempRow2=ui.row(); ui.add(left,tempRow2,-1,26);
            ui.weight(tempRow2,ui.button("150°C",()->gameplay("temperature",150)),1);
            ui.gap(tempRow2,4);
            ui.weight(tempRow2,ui.button("250°C",()->gameplay("temperature",250)),1);
            ui.gap(tempRow2,4);
            ui.weight(tempRow2,new View(ui.activity),1);
            ui.gap(left,8);
            ui.add(left,ui.label("周期快捷操作：",11,GmUi.DIM),-1,18);
            ui.gap(left,2);
            LinearLayout actRow=ui.row(); ui.add(left,actRow,-1,26);
            ui.weight(actRow,ui.button("全员回满血量",()->gameplay("endless_heal",true)),1);
            ui.gap(actRow,6);
            ui.weight(actRow,ui.button("重置本期层数",()->gameplay("endless_reset",true)),1);
            ui.gap(left,6);

            ui.gap(split,8);
            View divider=new View(ui.activity); divider.setBackgroundColor(GmUi.EDGE);
            ui.add(split,divider,1,-1);
            ui.gap(split,8);

            LinearLayout rightHost=ui.col(); ui.weight(split,rightHost,1);
            LinearLayout right=ui.col(); ui.scroll(rightHost,right);
            ui.add(right,ui.title("本期深渊"),-1,22);
            choice=ui.label("正在读取",12,GmUi.DIM);
            ui.add(right,choice,-1,24);
            records=ui.label("",11,GmUi.DIM);
            ui.add(right,records,-1,-2);
            ui.gap(right,6);
            ui.add(right,ui.title("模拟舰长互动 · 双深渊共用"),-1,22);
            LinearLayout row=ui.row();
            ui.add(right,row,-1,30);
            String[] labels={"标准","轻度","和平"};
            for(int i=0;i<keys.length;i++){
                final String key=keys[i];
                if(i>0) ui.gap(row,4);
                modes[i]=ui.button(labels[i],()->gameplay("endless_interaction",key));
                ui.weight(row,modes[i],1);
            }
            modeHint=ui.label("",11,GmUi.DIM);
            ui.add(right,modeHint,-1,-2);
            ui.gap(right,8);
            reselect=ui.button("重新选择本期深渊",()->{
                JSONObject live=data.section("gameplay").optJSONObject("endless");
                if(live!=null) gameplay("endless_reselect",live.optLong("begin"));
            });
            ui.add(right,reselect,-1,30);
            ui.gap(right,8);
            ui.add(right,ui.label("请先返回舰桥或挑战页。重选后再进入深渊，选定即锁定。两边进度和领奖记录均保留，下期预约不变。",11,GmUi.DIM),-1,-2);

            data.observers.add(this::read);
            read();
        }
        void read() {
            JSONObject g=data.section("gameplay");
            JSONObject e=g.optJSONObject("endless");
            tierBox.removeAllViews();
            reselect.setEnabled(false);
            for(TextView b:modes) b.setEnabled(false);
            modeHint.setText("");
            records.setText("");
            choice.setText("未解锁");
            if(e==null||!e.optBoolean("available")) {
                summary.setText("当前舰长等级未解锁深渊（需 Lv.25+）");
                return;
            }
            int selected=e.optInt("current_mode");
            boolean busy=e.optBoolean("in_battle");
            String mode=e.optString("interaction_mode","standard");
            for(int i=0;i<modes.length;i++){
                ui.style(modes[i],keys[i].equals(mode));
                modes[i].setEnabled(!busy);
            }
            modeHint.setText(("peace".equals(mode)?"和平 · 只追榜，不再发起攻防":
                "light".equals(mode)?"轻度 · 每在线小时至多受袭 1 次，禁用重型炸弹":
                "标准 · 每在线小时至多受袭 2 次")
                +"。已有事件仍结算，设置跨期保留。");
            choice.setText(busy?"请先退出战斗":selected==1?"已选 · 无尽深渊":selected==2?"已选 · 迪拉克之海":
                e.optBoolean("reselect_pending")?"已解锁，等待重选":"等待首次选择");
            reselect.setEnabled(selected!=0&&!busy);
            reselect.setAlpha(reselect.isEnabled()?1f:0.5f);
            JSONObject sea=g.optJSONObject("ow_endless");
            if(sea!=null) records.setText("无尽深渊　"+e.optInt("progress")+" 层　已领至 "+e.optInt("reward_progress")+" 层"
                +"\n迪拉克之海　"+sea.optInt("score")+" 分　已领至 "+sea.optInt("reward_progress")+" 分");
            int curGroup=e.optInt("group_level");
            summary.setText("组别 "+curGroup+" | 进度 "+e.optInt("progress")+"/"+e.optInt("max_level")
                +" 层\n温度 "+e.optInt("temperature")+"°C | 受伤女武神 "+e.optInt("injured_count"));
            JSONArray tiers=e.optJSONArray("tiers");
            if(tiers!=null) {
                LinearLayout row=null;
                int count=tiers.length();
                for(int i=0;i<count;i++) {
                    JSONObject tr=tiers.optJSONObject(i); if(tr==null) continue;
                    if(i%3==0) {
                        if(i>0) ui.gap(tierBox,4);
                        row=ui.row(); ui.add(tierBox,row,-1,26);
                    } else {
                        ui.gap(row,4);
                    }
                    final int gl=tr.optInt("group_level");
                    TextView btn=ui.button("组"+gl+"("+tr.optInt("max_level")+"层)",()->gameplay("endless_group",gl));
                    ui.single(btn);
                    ui.style(btn,gl==curGroup);
                    ui.weight(row,btn,1);
                }
                if(row!=null&&count%3!=0) {
                    for(int j=count%3;j<3;j++) {
                        ui.gap(row,4);
                        ui.weight(row,new View(ui.activity),1);
                    }
                }
            }
        }
    }

    private final class Arena {
        final LinearLayout view, candidates;
        final List<BossCard> cards=new ArrayList<>();
        final List<JSONObject> bosses=new ArrayList<>();
        final BossCard[] slots=new BossCard[3];
        final List<Integer> selected=new ArrayList<>();
        final TextView[] subTabs=new TextView[2];
        final TextView count, lineupTitle, apply, restore;
        private int period=0; // 0 = 本期记忆战场, 1 = 下期记忆战场

        Arena() {
            view=ui.row(); candidates=ui.card(6); LinearLayout lineup=ui.card(6);
            ui.weight(view,candidates,68); ui.gap(view,8); ui.weight(view,lineup,32);
            LinearLayout top=ui.row(); ui.add(candidates,top,-1,25);
            subTabs[0]=ui.button("本期记忆战场",()->switchPeriod(0));
            subTabs[1]=ui.button("下期记忆战场",()->switchPeriod(1));
            ui.add(top,subTabs[0],-2,24); ui.gap(top,4); ui.add(top,subTabs[1],-2,24);
            ui.gap(candidates,3);
            count=ui.label("",11,0xff6ce9b6); ui.add(candidates,count,-1,22);
            LinearLayout list=ui.col(); ui.scroll(candidates,list);
            cardList=list;
            lineupTitle=ui.title("本期阵容");
            ui.add(lineup,lineupTitle,-1,21);
            for(int i=0;i<slots.length;i++) {
                int slot=i; ui.gap(lineup,3);
                slots[i]=new BossCard(()->{if(slot<selected.size()) {selected.remove(slot); update();}});
                ui.weight(lineup,slots[i].view,1);
            }
            ui.gap(lineup,3);
            apply=ui.button("应用到本期并重置",()->{
                JSONArray value=new JSONArray(); for(Integer id:selected) value.put(id);
                gameplay(period==0?"current_bosses":"bosses",value);
            }); ui.add(lineup,apply,-1,26);
            ui.gap(lineup,3);
            restore=ui.button("重置本期进度与锁定",()->{
                if(period==0) gameplay("exboss_reset",true);
                else gameplay("bosses",JSONObject.NULL);
            }); ui.add(lineup,restore,-1,25);
            data.observers.add(this::read); update();
        }
        LinearLayout cardList;
        void switchPeriod(int p) {
            period=p;
            loadSelection();
            update();
        }
        void loadSelection() {
            JSONObject settings=data.section("gameplay");
            selected.clear();
            JSONArray ids=null;
            if(period==0) {
                JSONObject cur=settings.optJSONObject("current_exboss");
                if(cur!=null) {
                    ids=cur.optJSONArray("roots");
                    if(ids==null) ids=cur.optJSONArray("bosses");
                }
            } else {
                ids=settings.optJSONArray("next_bosses");
            }
            if(ids!=null) for(int i=0;i<ids.length();i++) {
                int id=ids.optInt(i);
                if(id>0&&selected.size()<3&&!selected.contains(id)) selected.add(id);
            }
        }
        void read() {
            JSONObject settings=data.section("gameplay");
            bosses.clear(); bosses.addAll(GmData.objects(settings.optJSONArray("bosses")));
            loadSelection();
            cards.clear(); cardList.removeAllViews(); LinearLayout row=null;
            for(int i=0;i<bosses.size();i++) {
                if(i%3==0) {row=ui.row(); ui.add(cardList,row,-1,72);}
                final int id=bosses.get(i).optInt("id");
                BossCard card=new BossCard(()->{if(!selected.remove(Integer.valueOf(id))) {
                    if(selected.size()==3) {ui.toast("先移除一名首领"); return;} selected.add(id);
                } update();}); cards.add(card); ui.weight(row,card.view,1); ui.gap(row,3);
            }
            update();
        }
        JSONObject find(int id) { for(JSONObject b:bosses) if(b.optInt("id")==id) return b; return null; }
        void update() {
            for(int i=0;i<subTabs.length;i++) ui.style(subTabs[i],i==period);
            if(period==0) {
                JSONObject cur=data.section("gameplay").optJSONObject("current_exboss");
                if(cur!=null&&cur.optBoolean("available")) {
                    count.setText("档位 "+cur.optInt("rank_id")+" | 挑战 "+cur.optInt("enter_times")+"/"+cur.optInt("max_times")
                        +" | 总分 "+cur.optInt("total_score")+" | 已选 "+selected.size()+"/3");
                } else {
                    count.setText("未解锁（需 Lv.38+） | 已选 "+selected.size()+"/3");
                }
                lineupTitle.setText("本期阵容");
                apply.setText("应用到本期并重置");
                restore.setText("重置本期进度与锁定");
            } else {
                count.setText("下期轮换配置 | 已选 "+selected.size()+"/3");
                lineupTitle.setText("下期阵容");
                apply.setText("应用到下期配置");
                restore.setText("恢复下期默认轮换");
            }
            for(int i=0;i<cards.size();i++) {JSONObject b=bosses.get(i); cards.get(i).bind(b,selected.indexOf(b.optInt("id"))+1,true);}
            for(int i=0;i<slots.length;i++) slots[i].bind(i<selected.size()?find(selected.get(i)):null,0,i<selected.size());
            ui.enabled(apply,selected.size()==3); ui.style(apply,true);
        }
    }

    private final class Weekday {
        final LinearLayout view, actList;
        final TextView summary, modeLabel, allOpenBtn, resetBtn;
        boolean allOpen=false;

        Weekday() {
            view=ui.row();

            LinearLayout leftCard=ui.card(6);
            ui.weight(view,leftCard,56);
            ui.gap(view,8);

            LinearLayout rightCard=ui.card(10);
            ui.weight(view,rightCard,44);

            summary=ui.label("材料与周常：读取中...",11,0xff6ce9b6);
            ui.single(summary);
            ui.add(leftCard,summary,-1,20);
            ui.gap(leftCard,4);

            actList=ui.col();
            ui.scroll(leftCard,actList);

            ui.add(rightCard,ui.title("材料关与周常活动"),-1,22);
            ui.gap(rightCard,4);

            modeLabel=ui.label("当前模式：读取中...",11,0xff6ce9b6);
            modeLabel.setLineSpacing(0,1.25f);
            ui.add(rightCard,modeLabel,-1,-2);
            ui.gap(rightCard,6);

            TextView note=ui.label(
                "• 切换全天候开放后重进活动界面或重启生效\n"
                +"• 重置今日次数将清空今日已打与额外购买次数",
                10,GmUi.DIM);
            note.setLineSpacing(0,1.25f);
            ui.add(rightCard,note,-1,-2);

            ui.spring(rightCard);

            allOpenBtn=ui.button("开启全天候开放（11项全开）",()->gameplay("weekday_all_open",!allOpen));
            ui.single(allOpenBtn);
            ui.style(allOpenBtn,true);
            ui.add(rightCard,allOpenBtn,-1,28);
            ui.gap(rightCard,6);

            resetBtn=ui.button("重置今日材料关次数",()->gameplay("weekday_reset_today",true));
            ui.single(resetBtn);
            ui.add(rightCard,resetBtn,-1,26);

            data.observers.add(this::read);
            read();
        }

        void read() {
            JSONObject g=data.section("gameplay");
            JSONObject wd=g.optJSONObject("weekday");
            actList.removeAllViews();
            if(wd==null) {
                summary.setText("材料与周常：等待同步...");
                modeLabel.setText("当前模式：读取中...");
                return;
            }
            allOpen=wd.optBoolean("all_open");
            int openCnt=wd.optInt("open_today_count");
            int totalCnt=wd.optInt("total_activities",11);
            int winsToday=wd.optInt("total_wins_today");
            summary.setText("今日 "+wd.optString("day","")+" · 开放 "+openCnt+"/"+totalCnt+" 项 · 已通 "+winsToday+" 次");
            if(allOpen) {
                modeLabel.setText("当前模式：全天候开放（11 项全开）\n覆盖按星期轮换规则，随时可直接进入");
                allOpenBtn.setText("关闭全天候开放（恢复轮换）");
                ui.style(allOpenBtn,false);
            } else {
                modeLabel.setText("当前模式：按星期轮换（默认）\n非当日活动可在游戏内花 3000 金币临时开启");
                allOpenBtn.setText("开启全天候开放（11项全开）");
                ui.style(allOpenBtn,true);
            }

            JSONArray arr=wd.optJSONArray("activities");
            if(arr!=null) {
                for(int i=0;i<arr.length();i++) {
                    JSONObject item=arr.optJSONObject(i);
                    if(item==null) continue;
                    LinearLayout row=ui.row();
                    ui.pad(row,6);
                    boolean open=item.optBoolean("is_open");
                    row.setBackground(ui.shape(GmUi.FIELD,open?0xff2e5d6b:GmUi.BORDER,6));
                    TextView name=ui.label(item.optString("name","活动"+item.optInt("id")),10,open?GmUi.TEXT:GmUi.DIM);
                    ui.single(name);
                    ui.weight(row,name,1);
                    ui.gap(row,6);
                    int w=item.optInt("wins");
                    int lim=item.optInt("max_times")+item.optInt("exchanges");
                    String st=(open?"开放 ":"未开 ")+w+"/"+lim;
                    TextView status=ui.label(st,10,open?0xff6ce9b6:GmUi.DIM);
                    ui.single(status);
                    ui.add(row,status,-2,-2);
                    ui.add(actList,row,-1,-2);
                    if(i+1<arr.length()) ui.gap(actList,3);
                }
            }
        }
    }

    private void gameplay(String option,Object value) {
        JSONObject settings=data.section("gameplay");
        if(!settings.has("effective_begin")) return;
        String msg="已设置下周记忆战场阵容";
        if("temperature".equals(option)) msg="已应用深渊温度设置";
        else if("endless_group".equals(option)) msg="已切换深渊组别";
        else if("endless_heal".equals(option)) msg="已恢复深渊女武神血量";
        else if("endless_interaction".equals(option)) msg="已更新双深渊互动设置";
        else if("endless_reselect".equals(option)) msg="本期已解锁，请从挑战页重新进入深渊";
        else if("endless_reset".equals(option)) msg="已重置本期深渊进度";
        else if("current_bosses".equals(option)) msg="已应用本期记忆战场阵容并重置";
        else if("exboss_reset".equals(option)) msg="已重置本期记忆战场进度与锁定";
        else if("weekday_all_open".equals(option)) {
            msg=Boolean.TRUE.equals(value)
                ?"已开启材料关全天候开放，重进活动界面或重启生效"
                :"已恢复材料关按星期轮换，重进活动界面或重启生效";
        }
        else if("weekday_reset_today".equals(option)) msg="已重置今日材料关挑战与购买次数";
        final String toast=msg;
        data.commands.send(GmCommands.command("gameplay","option",option,"value",value,
                "effective_begin",settings.optLong("effective_begin")),
            reply->applied(reply,toast));
    }

    private void applied(JSONObject reply,String message) {
        data.accept(reply);
        ui.toast(message);
    }

    private final class BossCard {
        final FrameLayout view;
        final ImageView portrait;
        final TextView title, order;
        BossCard(Runnable action) {
            view=new FrameLayout(ui.activity); view.setClipToOutline(true);
            portrait=new ImageView(ui.activity); portrait.setScaleType(ImageView.ScaleType.CENTER_CROP);
            view.addView(portrait,new FrameLayout.LayoutParams(-1,-1));
            title=ui.label("",12,GmUi.TEXT); title.setGravity(Gravity.CENTER); ui.single(title);
            title.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{0x00121a27,0xe6101825}));
            view.addView(title,new FrameLayout.LayoutParams(-1,ui.px(23),Gravity.BOTTOM));
            order=ui.label("",12,GmUi.INK); order.setGravity(Gravity.CENTER);
            order.setBackground(ui.shape(0xff51d6f5,0,12));
            FrameLayout.LayoutParams p=new FrameLayout.LayoutParams(ui.px(20),ui.px(20),Gravity.TOP|Gravity.END);
            p.setMargins(0,ui.px(5),ui.px(5),0); view.addView(order,p);
            view.setForeground(ui.shape(0,GmUi.BORDER,8)); view.setOnClickListener(v->action.run());
        }
        void bind(JSONObject boss,int position,boolean enabled) {
            view.setBackground(ui.shape(GmUi.FIELD,0,8));
            view.setForeground(ui.shape(0,position>0?0xff51d6f5:GmUi.BORDER,8));
            title.setText(boss==null?"待选择":boss.optString("name")); view.setContentDescription(title.getText());
            art.bind(portrait,boss==null?"":boss.optString("art"),ui.px(160));
            order.setVisibility(position>0?View.VISIBLE:View.GONE); order.setText(Integer.toString(position));
            view.setEnabled(enabled); view.setClickable(enabled);
        }
    }
}

