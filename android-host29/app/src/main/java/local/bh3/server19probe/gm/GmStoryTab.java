package local.bh3.server19probe.gm;

import android.app.AlertDialog;
import android.graphics.drawable.GradientDrawable;
import android.view.*;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.*;

final class GmStoryTab {
    final LinearLayout view;
    private final GmUi ui;
    private final GmData data;
    private final GmArtwork art;
    private final FrameLayout content;
    private final TextView[] tabs=new TextView[3];
    private final TextView locked;
    private final MainStory mainStory;
    private final ExtraStory extraStory;
    private final OpenWorldPanel openWorld;
    private int mode;

    GmStoryTab(GmUi ui,GmData data,GmArtwork art) {
        this.ui=ui; this.data=data; this.art=art;
        view=ui.col(); ui.pad(view,10);
        LinearLayout bar=ui.row(); ui.add(view,bar,-1,26); ui.gap(view,8);
        tabs[0]=ui.button("主线剧情",()->select(0));
        tabs[1]=ui.button("外传 / 编年史",()->select(1));
        tabs[2]=ui.button("开放世界",()->select(2));
        ui.add(bar,tabs[0],-2,25); ui.gap(bar,3); ui.add(bar,tabs[1],-2,25); ui.gap(bar,3); ui.add(bar,tabs[2],-2,25);
        ui.gap(bar,3);
        ui.add(bar,ui.button("派遣倍率",()->{
            int current=data.section("gameplay").optInt("dispatch_speed",10);
            int[] rates={1,5,10,20,60};
            String[] labels={"原速","5 倍","10 倍","20 倍","60 倍"};
            int selected=2;
            for(int i=0;i<rates.length;i++) if(rates[i]==current) selected=i;
            new AlertDialog.Builder(ui.activity)
                .setTitle("新远征与探险耗时倍率")
                .setSingleChoiceItems(labels,selected,(dialog,which)->{
                    gameplay("dispatch_speed",rates[which]);
                    dialog.dismiss();
                }).setNegativeButton("取消",null).show();
        }),-2,25);
        content=new FrameLayout(ui.activity); ui.weight(view,content,1);
        mainStory=new MainStory();
        extraStory=new ExtraStory();
        openWorld=new OpenWorldPanel();
        locked=ui.label("",14,GmUi.DIM); locked.setGravity(Gravity.CENTER);
        for(View v:new View[]{mainStory.view,extraStory.view,openWorld.view,locked}) {
            content.addView(v,new FrameLayout.LayoutParams(-1,-1));
        }
        data.observers.add(()->select(mode));
        select(0);
    }

    private void select(int index) {
        mode=index;
        boolean loaded=data.section("gameplay").has("effective_begin");
        mainStory.view.setVisibility(loaded&&index==0?View.VISIBLE:View.GONE);
        extraStory.view.setVisibility(loaded&&index==1?View.VISIBLE:View.GONE);
        openWorld.view.setVisibility(loaded&&index==2?View.VISIBLE:View.GONE);
        locked.setVisibility(!loaded?View.VISIBLE:View.GONE);
        locked.setText("正在读取主线与外传数据");
        for(int i=0;i<tabs.length;i++) ui.style(tabs[i],i==index);
        if(loaded&&index==2) openWorld.refresh();
    }

    private final class MainStory {
        final LinearLayout view, chapterList;
        final TextView totalSummary, coverTitle, chapterDetail, unlockBtn, restoreBtn, resetBtn;
        final ImageView coverImg;
        final List<LinearLayout> rowViews=new ArrayList<>();
        final List<TextView> rowProgress=new ArrayList<>();
        final Map<Integer,JSONObject> liveChapters=new HashMap<>();
        int selectedIdx=0;
        boolean hasBackup=false;
        int backupCleared=0;
        boolean allCleared=false;

        MainStory() {
            view=ui.row();

            // Left: chapter list
            LinearLayout leftCard=ui.card(6);
            ui.weight(view,leftCard,37);
            ui.gap(view,8);

            // Right: horizontal split -> controls on left + full-height portrait cover poster on right
            LinearLayout rightCard=ui.row();
            ui.pad(rightCard,8);
            rightCard.setBackground(ui.shape(GmUi.CARD,GmUi.EDGE,10));
            ui.weight(view,rightCard,63);

            totalSummary=ui.label("主线总进度：读取中...",11,0xff6ce9b6);
            ui.single(totalSummary);
            ui.add(leftCard,totalSummary,-1,20);
            ui.gap(leftCard,4);

            chapterList=ui.col();
            ui.scroll(leftCard,chapterList);
            buildChapterRows();

            // Right-left: chapter info + concise note + 3 stacked full-width action buttons
            LinearLayout infoCol=ui.col();
            ui.weight(rightCard,infoCol,1);

            coverTitle=ui.title("主线剧情");
            ui.single(coverTitle);
            ui.add(infoCol,coverTitle,-1,20);
            ui.gap(infoCol,4);

            chapterDetail=ui.label("",10,0xff6ce9b6);
            chapterDetail.setLineSpacing(0,1.25f);
            ui.add(infoCol,chapterDetail,-1,-2);
            ui.gap(infoCol,5);

            TextView note=ui.label(
                "• 全通满星后重进主线或重启生效\n"
                +"• 重置至 1-1 会清空全部进度（需确认）",
                10,GmUi.DIM);
            note.setLineSpacing(0,1.2f);
            ui.add(infoCol,note,-1,-2);

            ui.spring(infoCol);

            unlockBtn=ui.button("第 1 章全通满星",this::unlockSelectedChapter);
            ui.single(unlockBtn);
            ui.style(unlockBtn,true);
            ui.add(infoCol,unlockBtn,-1,26);
            ui.gap(infoCol,4);

            restoreBtn=ui.button("恢复解锁前进度（无备份）",this::confirmRestore);
            ui.single(restoreBtn);
            ui.add(infoCol,restoreBtn,-1,24);
            ui.gap(infoCol,4);

            resetBtn=ui.button("重置主线至 1-1",this::confirmReset);
            ui.single(resetBtn);
            ui.add(infoCol,resetBtn,-1,24);

            // Right-right: full-height portrait chapter cover preview (254x398 ~ 0.638 aspect -> 116x182)
            ui.gap(rightCard,8);
            FrameLayout coverBox=new FrameLayout(ui.activity);
            coverBox.setClipToOutline(true);
            coverBox.setBackground(ui.shape(GmUi.FIELD,0,8));
            coverBox.setForeground(ui.shape(0,GmUi.BORDER,8));

            coverImg=new ImageView(ui.activity);
            coverImg.setScaleType(ImageView.ScaleType.CENTER_CROP);
            coverBox.addView(coverImg,new FrameLayout.LayoutParams(-1,-1));

            ui.add(rightCard,coverBox,116,-1);

            data.observers.add(this::read);
            read();
        }

        private void buildChapterRows() {
            chapterList.removeAllViews();
            rowViews.clear();
            rowProgress.clear();
            for(int i=0;i<data.storyChapters.size();i++) {
                final int idx=i;
                JSONObject ch=data.storyChapters.get(i);
                LinearLayout row=ui.col();
                ui.pad(row,7);
                row.setBackground(ui.shape(GmUi.FIELD,GmUi.BORDER,6));
                TextView name=ui.label(ch.optString("name","第"+ch.optInt("id")+"章"),11,GmUi.TEXT);
                ui.single(name);
                ui.add(row,name,-1,-2);
                ui.gap(row,2);
                TextView prog=ui.label("—",10,GmUi.DIM);
                ui.single(prog);
                ui.add(row,prog,-1,-2);
                row.setOnClickListener(v->{
                    selectedIdx=idx;
                    updateSelection();
                });
                ui.add(chapterList,row,-1,-2);
                if(i+1<data.storyChapters.size()) ui.gap(chapterList,4);
                rowViews.add(row);
                rowProgress.add(prog);
            }
        }

        void read() {
            JSONObject g=data.section("gameplay");
            JSONObject st=g.optJSONObject("story");
            liveChapters.clear();
            if(st!=null) {
                int clr=st.optInt("cleared_stages");
                int tot=st.optInt("total_stages",628);
                int es=st.optInt("earned_stars");
                int ts=st.optInt("total_stars");
                allCleared=st.optBoolean("all_cleared_full_stars");
                hasBackup=st.optBoolean("has_backup");
                backupCleared=st.optInt("backup_cleared_stages");
                totalSummary.setText("总进度 "+clr+"/"+tot+" 关  ·  ★ "+es+"/"+ts
                    +(allCleared?"（全通满星）":""));
                JSONArray chs=st.optJSONArray("chapters");
                if(chs!=null) {
                    for(int i=0;i<chs.length();i++) {
                        JSONObject c=chs.optJSONObject(i);
                        if(c!=null) liveChapters.put(c.optInt("id"),c);
                    }
                }
            } else {
                allCleared=false;
                hasBackup=false;
                backupCleared=0;
                totalSummary.setText("主线总进度：等待同步...");
            }

            for(int i=0;i<data.storyChapters.size()&&i<rowProgress.size();i++) {
                int cid=data.storyChapters.get(i).optInt("id");
                JSONObject live=liveChapters.get(cid);
                if(live!=null) {
                    rowProgress.get(i).setText("已通 "+live.optInt("cleared_stages")+"/"+live.optInt("total_stages")
                        +" 关 · ★ "+live.optInt("earned_stars")+"/"+live.optInt("total_stars"));
                } else {
                    rowProgress.get(i).setText("读取中...");
                }
            }

            if(hasBackup) {
                restoreBtn.setText("恢复解锁前进度（"+backupCleared+"关）");
                ui.enabled(restoreBtn,true);
            } else {
                restoreBtn.setText("恢复解锁前进度（无备份）");
                ui.enabled(restoreBtn,false);
            }

            updateSelection();
        }

        private void unlockSelectedChapter() {
            if(data.storyChapters.isEmpty()) return;
            int idx=Math.max(0,Math.min(selectedIdx,data.storyChapters.size()-1));
            int cid=data.storyChapters.get(idx).optInt("id",11);
            gameplay("story_unlock_all",cid);
        }

        private void updateSelection() {
            if(data.storyChapters.isEmpty()) return;
            if(selectedIdx<0||selectedIdx>=data.storyChapters.size()) selectedIdx=0;
            for(int i=0;i<rowViews.size();i++) {
                boolean sel=(i==selectedIdx);
                rowViews.get(i).setBackground(ui.shape(
                    sel?0xff1a2b40:GmUi.FIELD,
                    sel?0xff51d6f5:GmUi.BORDER,
                    6));
            }
            JSONObject ch=data.storyChapters.get(selectedIdx);
            int cid=ch.optInt("id");
            coverTitle.setText(ch.optString("name","第"+cid+"章"));
            art.bind(coverImg,ch.optString("cover",""),ui.px(420));
            JSONObject live=liveChapters.get(cid);
            boolean upToFull=live!=null&&live.optBoolean("up_to_full_cleared");
            String rangeLabel=cid<=1?"第 1 章":(cid>=11?"第 1~11 章（全通）":"第 1~"+cid+" 章");
            if(upToFull) {
                unlockBtn.setText(rangeLabel+"已全通满星");
                ui.enabled(unlockBtn,false);
            } else {
                unlockBtn.setText(rangeLabel+"全通满星");
                ui.enabled(unlockBtn,true);
                ui.style(unlockBtn,true);
            }
            if(live!=null) {
                chapterDetail.setText(
                    "普通 "+live.optInt("normal_cleared")+"/"+live.optInt("normal_total")
                    +" · 困难 "+live.optInt("hard_cleared")+"/"+live.optInt("hard_total")
                    +" · 噩梦 "+live.optInt("supreme_cleared")+"/"+live.optInt("supreme_total")
                    +"\n本章星级：★ "+live.optInt("earned_stars")+"/"+live.optInt("total_stars"));
            } else {
                chapterDetail.setText("第 "+cid+" 章进度读取中...");
            }
        }

        private void confirmRestore() {
            if(!hasBackup) return;
            new AlertDialog.Builder(ui.activity)
                .setTitle("确认恢复解锁前进度")
                .setMessage("将主线进度恢复至一键解锁前的状态（当时已通关 "+backupCleared+" 关），当前解锁的后续章节与满星记录将被覆盖。\n\n操作完成后请重新进入主线界面或重启客户端生效。")
                .setNegativeButton("取消",null)
                .setPositiveButton("确认恢复",(d,w)->gameplay("story_restore",true))
                .show();
        }

        private void confirmReset() {
            new AlertDialog.Builder(ui.activity)
                .setTitle("确认重置主线至 1-1")
                .setMessage("此操作将清空全部 1~11 章主线通关进度、挑战星级、章节星级奖励记录以及解锁前备份，无法撤销。\n\n确定要重置到 1-1 重新推图吗？")
                .setNegativeButton("取消",null)
                .setPositiveButton("确认重置",(d,w)->gameplay("story_reset",true))
                .show();
        }
    }

    private final class ExtraStory {
        final LinearLayout view, lineList;
        final TextView totalSummary, coverTitle, lineDetail, unlockBtn, unlockAllBtn, resetChalBtn, resetLineBtn;
        final ImageView coverImg;
        final List<JSONObject> liveLines=new ArrayList<>();
        final List<LinearLayout> rowViews=new ArrayList<>();
        final List<TextView> rowNames=new ArrayList<>();
        final List<TextView> rowProgress=new ArrayList<>();
        int selectedIdx=0;
        boolean allCleared=false;

        ExtraStory() {
            view=ui.row();

            // Left: 6 chronicles lines list
            LinearLayout leftCard=ui.card(6);
            ui.weight(view,leftCard,37);
            ui.gap(view,8);

            // Right: horizontal split -> controls on left + portrait cover on right
            LinearLayout rightCard=ui.row();
            ui.pad(rightCard,8);
            rightCard.setBackground(ui.shape(GmUi.CARD,GmUi.EDGE,10));
            ui.weight(view,rightCard,63);

            totalSummary=ui.label("外传总进度：读取中...",11,0xff6ce9b6);
            ui.single(totalSummary);
            ui.add(leftCard,totalSummary,-1,20);
            ui.gap(leftCard,4);

            lineList=ui.col();
            ui.scroll(leftCard,lineList);

            // Right-left: info + note + stacked actions
            LinearLayout infoCol=ui.col();
            ui.weight(rightCard,infoCol,1);

            coverTitle=ui.title("外传 / 编年史");
            ui.single(coverTitle);
            ui.add(infoCol,coverTitle,-1,20);
            ui.gap(infoCol,4);

            lineDetail=ui.label("",10,0xff6ce9b6);
            lineDetail.setLineSpacing(0,1.25f);
            ui.add(infoCol,lineDetail,-1,-2);
            ui.gap(infoCol,5);

            TextView note=ui.label(
                "• 全通满星后重进编年史或重启生效\n"
                +"• 重置挑战会清空难度与女武神锁定",
                10,GmUi.DIM);
            note.setLineSpacing(0,1.2f);
            ui.add(infoCol,note,-1,-2);

            ui.spring(infoCol);

            LinearLayout unlockRow=ui.row();
            unlockBtn=ui.button("本篇全通满星",this::unlockSelectedLine);
            ui.single(unlockBtn);
            ui.style(unlockBtn,true);
            ui.weight(unlockRow,unlockBtn,3);
            ui.gap(unlockRow,4);
            unlockAllBtn=ui.button("6篇全通",()->gameplay("extra_story_unlock",true));
            ui.single(unlockAllBtn);
            ui.style(unlockAllBtn,true);
            ui.weight(unlockRow,unlockAllBtn,2);
            ui.add(infoCol,unlockRow,-1,26);
            ui.gap(infoCol,4);

            resetChalBtn=ui.button("重置本篇挑战与锁定",this::resetSelectedChallenge);
            ui.single(resetChalBtn);
            ui.add(infoCol,resetChalBtn,-1,24);
            ui.gap(infoCol,4);

            resetLineBtn=ui.button("重置本篇进度",this::confirmResetLine);
            ui.single(resetLineBtn);
            ui.add(infoCol,resetLineBtn,-1,24);

            // Right-right: portrait cover preview (172x400 -> 96x182)
            ui.gap(rightCard,8);
            FrameLayout coverBox=new FrameLayout(ui.activity);
            coverBox.setClipToOutline(true);
            coverBox.setBackground(ui.shape(GmUi.FIELD,0,8));
            coverBox.setForeground(ui.shape(0,GmUi.BORDER,8));

            coverImg=new ImageView(ui.activity);
            coverImg.setScaleType(ImageView.ScaleType.CENTER_CROP);
            coverBox.addView(coverImg,new FrameLayout.LayoutParams(-1,-1));

            ui.add(rightCard,coverBox,96,-1);

            data.observers.add(this::read);
            read();
        }

        private void ensureRows(int count) {
            if(rowViews.size()==count) return;
            lineList.removeAllViews();
            rowViews.clear();
            rowNames.clear();
            rowProgress.clear();
            for(int i=0;i<count;i++) {
                final int idx=i;
                LinearLayout row=ui.col();
                ui.pad(row,7);
                row.setBackground(ui.shape(GmUi.FIELD,GmUi.BORDER,6));
                TextView name=ui.label("",11,GmUi.TEXT);
                ui.single(name);
                ui.add(row,name,-1,-2);
                ui.gap(row,2);
                TextView prog=ui.label("—",10,GmUi.DIM);
                ui.single(prog);
                ui.add(row,prog,-1,-2);
                row.setOnClickListener(v->{
                    selectedIdx=idx;
                    updateSelection();
                });
                ui.add(lineList,row,-1,-2);
                if(i+1<count) ui.gap(lineList,4);
                rowViews.add(row);
                rowNames.add(name);
                rowProgress.add(prog);
            }
        }

        void read() {
            JSONObject g=data.section("gameplay");
            JSONObject ex=g.optJSONObject("extra_story");
            liveLines.clear();
            if(ex!=null) {
                int clr=ex.optInt("cleared_stages");
                int tot=ex.optInt("total_stages",107);
                int es=ex.optInt("earned_stars");
                int ts=ex.optInt("total_stars",321);
                allCleared=ex.optBoolean("all_cleared_full_stars");
                totalSummary.setText("总进度 "+clr+"/"+tot+" 关 · ★ "+es+"/"+ts+(allCleared?"（全通）":""));
                JSONArray arr=ex.optJSONArray("lines");
                if(arr!=null) {
                    for(int i=0;i<arr.length();i++) {
                        JSONObject item=arr.optJSONObject(i);
                        if(item!=null) liveLines.add(item);
                    }
                }
            } else {
                allCleared=false;
                totalSummary.setText("外传总进度：等待同步...");
            }

            ensureRows(liveLines.size());
            for(int i=0;i<liveLines.size();i++) {
                JSONObject ln=liveLines.get(i);
                int lid=ln.optInt("id");
                rowNames.get(i).setText(lid+". "+ln.optString("name","外传"+lid));
                int sc=ln.optInt("story_cleared"), st=ln.optInt("story_total");
                int cc=ln.optInt("challenge_cleared"), ct=ln.optInt("challenge_total");
                int es=ln.optInt("story_stars_earned")+ln.optInt("challenge_stars_earned");
                int ts=ln.optInt("story_stars_total")+ln.optInt("challenge_stars_total");
                rowProgress.get(i).setText("剧情 "+sc+"/"+st+" · 挑战 "+cc+"/"+ct+" · ★ "+es+"/"+ts);
            }

            if(allCleared) {
                unlockAllBtn.setText("6篇已满");
                ui.enabled(unlockAllBtn,false);
            } else {
                unlockAllBtn.setText("6篇全通");
                ui.enabled(unlockAllBtn,true);
                ui.style(unlockAllBtn,true);
            }

            updateSelection();
        }

        private void unlockSelectedLine() {
            if(liveLines.isEmpty()) return;
            int idx=Math.max(0,Math.min(selectedIdx,liveLines.size()-1));
            int lid=liveLines.get(idx).optInt("id",1);
            gameplay("extra_story_unlock",lid);
        }

        private void resetSelectedChallenge() {
            if(liveLines.isEmpty()) return;
            int idx=Math.max(0,Math.min(selectedIdx,liveLines.size()-1));
            int lid=liveLines.get(idx).optInt("id",1);
            gameplay("extra_story_reset_challenge",lid);
        }

        private void updateSelection() {
            if(liveLines.isEmpty()) return;
            if(selectedIdx<0||selectedIdx>=liveLines.size()) selectedIdx=0;
            for(int i=0;i<rowViews.size();i++) {
                boolean sel=(i==selectedIdx);
                rowViews.get(i).setBackground(ui.shape(
                    sel?0xff1a2b40:GmUi.FIELD,
                    sel?0xff51d6f5:GmUi.BORDER,
                    6));
            }
            JSONObject ln=liveLines.get(selectedIdx);
            int lid=ln.optInt("id");
            String name=ln.optString("name","外传"+lid);
            coverTitle.setText(lid+". "+name);
            art.bind(coverImg,ln.optString("cover",""),ui.px(420));

            int sc=ln.optInt("story_cleared"), st=ln.optInt("story_total");
            int ss=ln.optInt("story_stars_earned"), sst=ln.optInt("story_stars_total");
            int cc=ln.optInt("challenge_cleared"), ct=ln.optInt("challenge_total");
            int cs=ln.optInt("challenge_stars_earned"), cst=ln.optInt("challenge_stars_total");
            int diff=ln.optInt("challenge_difficulty");
            int lockedCnt=ln.optInt("locked_avatars");
            String diffText=diff<=0?"未选难度":(diff==1?"普通":(diff==2?"困难":"噩梦"));
            lineDetail.setText(
                "剧情 "+sc+"/"+st+"（★ "+ss+"/"+sst+"）\n"
                +"挑战 "+cc+"/"+ct+"（★ "+cs+"/"+cst+"） · "+diffText+" · 锁定 "+lockedCnt+" 人");

            boolean full=ln.optBoolean("full_cleared");
            if(full) {
                unlockBtn.setText("本篇已全通满星");
                ui.enabled(unlockBtn,false);
            } else {
                unlockBtn.setText("本篇全通满星");
                ui.enabled(unlockBtn,true);
                ui.style(unlockBtn,true);
            }

            boolean hasChal=cc>0||diff>0||lockedCnt>0;
            ui.enabled(resetChalBtn,hasChal);
            boolean hasAny=sc>0||hasChal||ln.optBoolean("story_finish_claimed");
            ui.enabled(resetLineBtn,hasAny);
        }

        private void confirmResetLine() {
            if(liveLines.isEmpty()) return;
            int idx=Math.max(0,Math.min(selectedIdx,liveLines.size()-1));
            JSONObject ln=liveLines.get(idx);
            int lid=ln.optInt("id");
            String name=ln.optString("name","外传"+lid);
            new AlertDialog.Builder(ui.activity)
                .setTitle("确认重置《"+name+"》")
                .setMessage("此操作将清空《"+name+"》的全部剧情与挑战进度、星级、成就奖励领取记录及女武神锁定状态，无法撤销。\n\n确定要重置本篇吗？")
                .setNegativeButton("取消",null)
                .setPositiveButton("确认重置",(d,w)->gameplay("extra_story_reset",lid))
                .show();
        }
    }

    private void gameplay(String option,Object value) {
        JSONObject settings=data.section("gameplay");
        if(!settings.has("effective_begin")) return;
        String msg="dispatch_speed".equals(option)?"新派遣已设为 "+value+" 倍，进行中的计时不变":"已更新进度";
        if("story_unlock_all".equals(option)) {
            int chNum=(value instanceof Number)?((Number)value).intValue():11;
            msg="已将"+(chNum<=1?"第 1 章":"第 1~"+chNum+" 章")+"设为全通满星（已实时推送，退出重进生效）";
        }
        else if("story_restore".equals(option)) msg="已恢复至解锁前的主线进度（已实时推送，退出重进生效）";
        else if("story_reset".equals(option)) msg="已重置主线至 1-1（已实时推送，退出重进生效）";
        else if("extra_story_unlock".equals(option)) {
            msg=(value instanceof Number)
                ?"已将当前外传设为全通满星（已实时推送，退出重进生效）"
                :"已将全部 6 篇外传设为全通满星（已实时推送，退出重进生效）";
        }
        else if("extra_story_reset_challenge".equals(option)) msg="已重置当前外传的挑战模式与女武神锁定（已实时推送）";
        else if("extra_story_reset".equals(option)) msg="已重置当前外传进度（已实时推送，退出重进生效）";
        else if("ow_set_cycle".equals(option)) msg="已更新当前激活地图的轮回进度（退回出击页重进生效）";
        else if("ow_open_map_select".equals(option)) msg="已清除激活状态（退回出击页重进开放世界即可重新选图激活）";
        else if("ow_unlock_all".equals(option)) msg="已解锁双图全部轮回、满级冒险与机甲（已实时推送）";
        else if("ow_set_quest_level".equals(option)) msg="已更新开放世界冒险等级（已实时推送）";
        else if("ow_reset_quests".equals(option)) msg="已刷新驱魔委托并恢复全员状态（已实时推送）";
        else if("ow_reset_map".equals(option)) msg="已重置该开放世界地图轮回进度（已实时推送）";
        final String toast=msg;
        data.commands.send(GmCommands.command("gameplay","option",option,"value",value,
                "effective_begin",settings.optLong("effective_begin")),
            reply->{
                data.accept(reply);
                ui.toast(toast);
            });
    }

    private final class OpenWorldPanel {
        final LinearLayout view;
        final TextView map1Tab, map2Tab, mapSelectBtn;
        final TextView mapTitle, statusText, cycleHint, resetMapBtn;
        final TextView[] cycleBtns=new TextView[4];
        final ImageView posterImg;
        int selectedMap=1;
        boolean syncedInitialMap=false;

        OpenWorldPanel() {
            view=ui.col();

            // Top bar: switch between Sakura Samsara & Schicksal HQ + Map Select button
            LinearLayout topBar=ui.row();
            map1Tab=ui.button("樱色轮回（八重村）",()->selectMap(1));
            ui.single(map1Tab);
            map2Tab=ui.button("天命总部",()->selectMap(2));
            ui.single(map2Tab);
            mapSelectBtn=ui.button("取消激活 / 重选地图",()->gameplay("ow_open_map_select",true));
            ui.single(mapSelectBtn);
            ui.add(topBar,map1Tab,-2,25); ui.gap(topBar,5);
            ui.add(topBar,map2Tab,-2,25);
            ui.spring(topBar);
            ui.add(topBar,mapSelectBtn,-2,25);
            ui.add(view,topBar,-1,26);
            ui.gap(view,6);

            // Main card: horizontal split -> controls on left + official map poster on right
            LinearLayout mainCard=ui.row();
            ui.pad(mainCard,8);
            mainCard.setBackground(ui.shape(GmUi.CARD,GmUi.EDGE,10));
            ui.weight(view,mainCard,1);

            // Left: info, cycle switcher, and compact single-row quick actions (zero overflow)
            LinearLayout leftCol=ui.col();
            ui.weight(mainCard,leftCol,1);

            mapTitle=ui.title("樱色轮回（八重村）");
            ui.single(mapTitle);
            ui.add(leftCol,mapTitle,-1,19);
            ui.gap(leftCol,3);

            statusText=ui.label("正在读取开放世界状态...",11,0xff6ce9b6);
            statusText.setLineSpacing(0,1.18f);
            ui.add(leftCol,statusText,-1,-2);
            ui.gap(leftCol,5);

            cycleHint=ui.label("点击轮回即刻激活并实时推送：",10,GmUi.DIM);
            ui.single(cycleHint);
            ui.add(leftCol,cycleHint,-1,14);
            ui.gap(leftCol,3);

            LinearLayout cycRow=ui.row();
            for(int i=0;i<4;i++) {
                final int slot=i;
                cycleBtns[i]=ui.button("",()->{
                    int cyc=(selectedMap==2)?(11+slot):(1+slot);
                    setCycle(selectedMap,cyc);
                });
                ui.single(cycleBtns[i]);
                ui.weight(cycRow,cycleBtns[i],1);
                if(i<3) ui.gap(cycRow,5);
            }
            ui.add(leftCol,cycRow,-1,25);

            ui.spring(leftCol);

            LinearLayout actRow=ui.row();
            TextView unlockBtn=ui.button("全解锁+机甲",()->gameplay("ow_unlock_all",true));
            ui.single(unlockBtn);
            ui.style(unlockBtn,true);
            TextView questBtn=ui.button("刷新委托/回血",()->gameplay("ow_reset_quests",true));
            ui.single(questBtn);
            resetMapBtn=ui.button("重置本图",this::confirmResetMap);
            ui.single(resetMapBtn);
            ui.weight(actRow,unlockBtn,1); ui.gap(actRow,5);
            ui.weight(actRow,questBtn,1); ui.gap(actRow,5);
            ui.weight(actRow,resetMapBtn,1);
            ui.add(leftCol,actRow,-1,25);

            // Right: official OpenWorld poster (PicMapOW01 / PicMapOW02, 396x280)
            ui.gap(mainCard,8);
            FrameLayout posterBox=new FrameLayout(ui.activity);
            posterBox.setClipToOutline(true);
            posterBox.setBackground(ui.shape(GmUi.FIELD,0,8));
            posterBox.setForeground(ui.shape(0,GmUi.BORDER,8));

            posterImg=new ImageView(ui.activity);
            posterImg.setScaleType(ImageView.ScaleType.CENTER_CROP);
            posterBox.addView(posterImg,new FrameLayout.LayoutParams(-1,-1));

            ui.add(mainCard,posterBox,188,-1);

            data.observers.add(this::refresh);
            refresh();
        }

        private void selectMap(int mapId) {
            selectedMap=(mapId==2)?2:1;
            refresh();
        }

        private void setCycle(int mapId,int cycle) {
            try {
                JSONObject v=new JSONObject();
                v.put("map_id",mapId);
                v.put("cycle",cycle);
                gameplay("ow_set_cycle",v);
            } catch(Exception ignored) {}
        }

        private void confirmResetMap() {
            final int mid=selectedMap;
            String name=(mid==2)?"天命总部":"樱色轮回（八重村）";
            new AlertDialog.Builder(ui.activity)
                .setTitle("确认重置"+name)
                .setMessage("将"+name+"的轮回、剧情与委托重置回初始状态。\n\n确定要重置吗？")
                .setNegativeButton("取消",null)
                .setPositiveButton("确认重置",(d,w)->gameplay("ow_reset_map",mid))
                .show();
        }

        void refresh() {
            JSONObject ow=data.section("gameplay").optJSONObject("openworld");
            int active=(ow!=null)?ow.optInt("active_map_id",1):1;
            if(ow!=null && !syncedInitialMap && (active==1 || active==2)) {
                selectedMap=active;
                syncedInitialMap=true;
            }
            ui.style(map1Tab,selectedMap==1);
            ui.style(map2Tab,selectedMap==2);
            ui.style(mapSelectBtn,active==0);
            map1Tab.setText(active==1?"樱色轮回 · 激活中":"樱色轮回（八重村）");
            map2Tab.setText(active==2?"天命总部 · 激活中":"天命总部");

            String posterPath=(selectedMap==2)
                ?"prototype-assets/spriteoutput/openworld/PicMapOW02.png"
                :"prototype-assets/spriteoutput/openworld/PicMapOW01.png";
            art.bind(posterImg,posterPath,ui.px(420));

            boolean isThisActive=(active==selectedMap);
            if(selectedMap==1) {
                mapTitle.setText(isThisActive?"樱色轮回（八重村）· 当前激活":"樱色轮回（八重村）· 未激活");
                resetMapBtn.setText("重置樱色");
                for(int i=0;i<4;i++) cycleBtns[i].setText("第 "+(i+1)+" 轮回");
            } else {
                mapTitle.setText(isThisActive?"天命总部 · 当前激活":"天命总部 · 未激活");
                resetMapBtn.setText("重置天命");
                for(int i=0;i<4;i++) cycleBtns[i].setText("轮回 "+(11+i));
            }
            if(isThisActive) {
                cycleHint.setText("点击调整当前激活地图的轮回进度（退回出击页重进生效）：");
                cycleHint.setTextColor(GmUi.DIM);
            } else if(active==0) {
                cycleHint.setText("当前已清除激活，请退回出击页进入开放世界选图激活后再调轮回");
                cycleHint.setTextColor(0xfff5c26b);
            } else {
                cycleHint.setText("当前未激活此图，请先点右上角「取消激活 / 重选地图」进游戏激活");
                cycleHint.setTextColor(0xfff5c26b);
            }

            if(ow==null) {
                statusText.setText("正在读取开放世界状态...");
                for(int i=0;i<4;i++) ui.enabled(cycleBtns[i],false);
                return;
            }
            int c1=ow.optInt("map1_cycle",1);
            int lv1=ow.optInt("map1_quest_level",1);
            int q1=ow.optInt("map1_active_quests",0);
            int c2=ow.optInt("map2_cycle",11);
            int lv2=ow.optInt("map2_quest_level",1);
            int q2=ow.optInt("map2_active_quests",0);
            int st=ow.optInt("finished_stories",0);
            int mc=ow.optInt("mecha_count",0);
            String activeLabel=(active==2)?"天命总部":(active==1?"樱色轮回":"未激活（重进开放世界可选图）");
            if(selectedMap==1) {
                statusText.setText(
                    "全局激活："+activeLabel+"\n"
                    +"本图进度：第 "+c1+" 轮回 · 冒险 Lv."+lv1+" · 委托 "+q1+" 个 · 剧情 "+st+" 节");
                for(int i=0;i<4;i++) {
                    ui.enabled(cycleBtns[i],isThisActive);
                    ui.style(cycleBtns[i],isThisActive && c1==(i+1));
                }
            } else {
                statusText.setText(
                    "全局激活："+activeLabel+"\n"
                    +"本图进度：轮回 "+c2+" · 冒险 Lv."+lv2+" · 委托 "+q2+" 个 · 机甲 "+mc+" 台");
                for(int i=0;i<4;i++) {
                    ui.enabled(cycleBtns[i],isThisActive);
                    ui.style(cycleBtns[i],isThisActive && c2==(11+i));
                }
            }
        }
    }
}
