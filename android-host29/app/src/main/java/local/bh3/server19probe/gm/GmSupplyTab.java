package local.bh3.server19probe.gm;

import android.app.AlertDialog;
import android.widget.*;
import java.text.SimpleDateFormat;
import java.util.*;
import java.util.function.Consumer;
import org.json.*;

final class GmSupplyTab {
    final LinearLayout view;
    private final GmUi ui;
    private final GmData data;
    private final GmArtwork art;
    private final LinearLayout cards;
    private final TextView expansion, focused, version;
    private final Map<String,JSONObject> themes=new LinkedHashMap<>();
    private JSONObject state;
    private long revision;
    private boolean precision;

    GmSupplyTab(GmUi ui,GmData data,GmArtwork art) {
        this.ui=ui; this.data=data; this.art=art;
        view=ui.col(); ui.pad(view,6);
        LinearLayout bar=ui.row(); ui.add(view,bar,-1,29);
        expansion=ui.button("扩充",()->show(false));
        focused=ui.button("精准 A / B",()->show(true));
        version=ui.button("按版本切换",()->pick(true,this::preset));
        ui.add(bar,expansion,-2,26); ui.gap(bar,5); ui.add(bar,focused,-2,26);
        ui.spring(bar); ui.add(bar,version,-2,26); ui.enabled(version,false);
        ui.gap(view,4); cards=ui.row(); ui.weight(view,cards,1);
    }

    void refresh() {
        data.commands.send(GmCommands.command("supply_state"),this::accept);
    }

    private void accept(JSONObject reply) {
        state=reply.optJSONObject("supply");
        if(state==null) return;
        revision=reply.optLong("revision");
        themes.clear();
        for(JSONObject row:GmData.objects(reply.optJSONArray("themes"))) themes.put(row.optString("key"),row);
        ui.enabled(version,true);
        show(precision);
    }

    private void show(boolean focus) {
        if(state==null) return;
        precision=focus;
        ui.style(expansion,!focus); ui.style(focused,focus);
        cards.removeAllViews();
        new Channel(focus?3:5,focus?"精准 A":"扩充角色");
        ui.gap(cards,8);
        new Channel(focus?12:7,focus?"精准 B":"扩充装备");
    }

    private String label(String key) { return themes.get(key).optString("label"); }
    private String name(String key) { return themes.get(key).optString("name"); }

    private void pick(boolean role, Consumer<String> selected) {
        List<String> keys=new ArrayList<>();
        for(String k:themes.keySet()) if(k.startsWith(role?"E":"P")) keys.add(k);
        String[] labels=new String[keys.size()];
        for(int i=0;i<labels.length;i++) labels[i]=label(keys.get(i));
        new AlertDialog.Builder(ui.activity).setTitle(role?"选择角色主题":"选择装备组合")
            .setItems(labels,(d,i)->selected.accept(keys.get(i))).setNegativeButton("取消",null).show();
    }

    private void apply(int channel,String target,String mode) {
        data.commands.send(GmCommands.command("supply_switch","channel",channel,"target",target,
                "mode",mode,"revision",revision),reply->{
            accept(reply);
            ui.toast("切换成功，请退出补给页后重新进入");
        },error->{ ui.toast(error); refresh(); });
    }

    private void preset(String key) {
        JSONObject t=themes.get(key);
        String a=name(t.optString("a")), b=name(t.optString("b"));
        new AlertDialog.Builder(ui.activity).setTitle("切换四个补给频道？")
            .setMessage("扩充角色  "+name(key)+"\n扩充装备  "+a+"\n精准 A  "+a+"\n精准 B  "+b+
                "\n\n保留各频道抽数和记录。请先退出补给页。")
            .setNegativeButton("取消",null).setPositiveButton("切换",(d,i)->apply(5,key,"version")).show();
    }

    private final class Channel {
        final int channel;
        final String title,active;
        final ImageView poster;
        final TextView choice,button;
        String preview;

        Channel(int channel,String title) {
            this.channel=channel; this.title=title;
            JSONObject info=state.optJSONObject(String.valueOf(channel));
            active=info.optString("key");
            LinearLayout card=ui.card(6); ui.weight(cards,card,1);
            LinearLayout head=ui.row(); ui.add(card,head,-1,25);
            ui.add(head,ui.title(title),-2,-1); ui.spring(head);
            ui.add(head,ui.button("抽取记录",()->history(0)),-2,24);
            TextView current=ui.label("当前  "+label(active),11,GmUi.TEXT); ui.single(current);
            ui.add(card,current,-1,19);
            poster=new ImageView(ui.activity);
            poster.setScaleType(ImageView.ScaleType.FIT_CENTER);
            ui.weight(card,poster,1);
            choice=ui.button("",()->pick(channel==5,this::preview)); ui.single(choice);
            ui.add(card,choice,-1,27);
            JSONObject pity=info.optJSONObject("pity");
            String counts="十连 "+pity.optInt("ten")+"/10";
            if(channel==5) counts+="  ·  角色 "+pity.optInt("up")+"/100";
            if(channel==7) counts+="  ·  装备 "+pity.optInt("up")+"/50  ·  已集 "+info.optInt("owned")+"/4";
            ui.add(card,ui.label(counts,11,GmUi.DIM),-1,20);
            button=ui.button("切换补给",this::confirm);
            ui.style(button,true); ui.add(card,button,-1,26);
            preview(active);
        }

        void preview(String key) {
            preview=key;
            ui.setChoice(choice,title,label(key));
            choice.setTextColor(key.equals(active)?GmUi.TEXT:0xffffc780);
            art.bind(poster,"supply29/"+key+".png",ui.px(350));
            ui.enabled(button,!active.equals(key));
        }

        void confirm() {
            String text=title+"  "+name(preview);
            boolean link=channel==5;
            if(link) text+="\n扩充装备  "+name(themes.get(preview).optString("a"));
            AlertDialog.Builder dialog=new AlertDialog.Builder(ui.activity).setTitle("确认切换补给？")
                .setMessage(text+"\n\n保留各频道保底及记录。请先退出补给页。")
                .setNegativeButton("取消",null)
                .setPositiveButton(link?"角色与装备":"切换",(d,i)->apply(channel,preview,link?"linked":"single"));
            if(link) dialog.setNeutralButton("仅角色",(d,i)->apply(channel,preview,"single"));
            dialog.show();
        }

        void history(int page) {
            data.commands.send(GmCommands.command("supply_history","channel",channel,"page",page),reply->{
                JSONObject history=reply.optJSONObject("supply_history");
                LinearLayout contents=ui.col(); ui.pad(contents,10);
                SimpleDateFormat format=new SimpleDateFormat("yyyy-MM-dd HH:mm:ss",Locale.CHINA);
                for(JSONObject row:GmData.objects(history.optJSONArray("rows"))) {
                    String line=format.format(new Date(row.optLong("time")*1000L))+"  "+row.optString("theme_name");
                    ui.add(contents,ui.label(line,11,GmUi.DIM),-1,-2);
                    String item=row.optString("name");
                    if(row.optInt("split")>0) item+="  →  碎片 ×"+row.optInt("split");
                    if(!row.optString("bonus").isEmpty()) item+="  +  "+row.optString("bonus");
                    ui.add(contents,ui.label(item,12,GmUi.TEXT),-1,-2); ui.gap(contents,9);
                }
                if(contents.getChildCount()==0) ui.add(contents,ui.label("暂无抽取记录",12,GmUi.DIM),-1,-2);
                ScrollView scroll=new ScrollView(ui.activity); scroll.setBackgroundColor(GmUi.BG); scroll.addView(contents);
                AlertDialog dialog=new AlertDialog.Builder(ui.activity).setTitle(title+"记录 · 第 "+(page+1)+" 页")
                    .setView(scroll).setNeutralButton("返回补给",null)
                    .setNegativeButton("上一页",(view,button)->history(page-1))
                    .setPositiveButton("下一页",(view,button)->history(page+1)).show();
                dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(page>0);
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(history.optBoolean("more"));
            });
        }
    }
}
