package local.bh3.server19probe.editor;

import android.graphics.drawable.GradientDrawable;
import android.view.*;
import android.widget.*;
import org.json.JSONObject;
import java.util.*;
import java.util.function.IntConsumer;
import static local.bh3.server19probe.editor.SaveModel.*;
import static local.bh3.server19probe.editor.Ui.*;

final class Progress {
    final LinearLayout root;
    private final Editor e;
    private final Ui ui;
    private final SaveModel m;
    private final List<JSONObject> chapters,missions;
    private List<JSONObject> visibleStages=Collections.emptyList(),visibleMissions=Collections.emptyList();
    private final TextView main,extra,chapter,difficulty,stage,state,cycle,mission,unlockStage,maxChapter;
    private final LinearLayout difficultyRow;
    private final TextView sakuraSave,sakuraError;
    private final ImageView chapterArt,sakuraArt;
    private boolean external;
    private int mainIndex,extraIndex,diff=1,stageIndex,cycleIndex=1,missionIndex;
    private final boolean compact;
    private final int upper,coverWidth;
    private static final int PANEL=CARD;
    private static final List<String> DIFFICULTIES=Arrays.asList("普通","困难","噩梦");

    Progress(Editor editor) {
        e=editor;ui=e.ui;m=e.model;
        compact=ui.compact;
        upper=compact?132:173;
        coverWidth=Math.round(upper*324f/456f);
        chapters=list(m.story.optJSONArray("chapters"));
        missions=list(obj(m.data,"openWorldMetadata").optJSONArray("stories"));
        for(int i=0;i<m.extraChapters.size();i++) {
            if(!list(m.extraChapters.get(i).optJSONArray("stages")).isEmpty()) { extraIndex=i; break; }
        }
        root=ui.column();
        ui.padding(root,10,8);
        CoverPanel story=new CoverPanel();
        chapterArt=story.cover;
        LinearLayout switcher=ui.row();
        main=ui.button("主线",true,()->setExternal(false));
        extra=ui.button("外传",false,()->setExternal(true));
        switcher.addView(main,ui.size(-2,compact?24:29));ui.space(switcher,3);switcher.addView(extra,ui.size(-2,compact?24:29));
        story.fields.addView(switcher);
        chapter=selector(story.fields,"章节");
        difficultyRow=field(story.fields,"难度");
        difficulty=ui.choice("");
        difficultyRow.addView(difficulty,ui.size(-2,compact?24:29));
        stage=selector(story.fields,"关卡");
        state=ui.text("",12,MUTED);
        ui.space(story.fields,compact?2:5);story.fields.addView(state);
        chapter.setOnClickListener(v->select(chapter,external?m.extraChapters:chapters,i->{
            if(external) extraIndex=i;else mainIndex=i;
            stageIndex=0;bindChapter();
        }));
        difficulty.setOnClickListener(v->ui.choose(difficulty,DIFFICULTIES,i->{diff=i+1;stageIndex=0;bindChapter();}));
        stage.setOnClickListener(v->select(stage,visibleStages,i->{stageIndex=i;bindStage();}));
        unlockStage=story.action("解锁到所选关卡",false,()->applyStages(0));
        maxChapter=story.action("本章全满星",false,()->applyStages(1));
        story.action("全部满星",true,()->applyStages(2));

        CoverPanel sakura=new CoverPanel();
        sakuraArt=sakura.cover;
        sakura.fields.addView(ui.title("樱色轮回"));
        cycle=selector(sakura.fields,"轮回");
        mission=selector(sakura.fields,"主线任务");
        cycle.setOnClickListener(v->ui.choose(cycle,Arrays.asList("第 1 轮回","第 2 轮回","第 3 轮回","第 4 轮回"),i->{
            cycleIndex=i+1;missionIndex=0;bindSakura();
        }));
        mission.setOnClickListener(v->select(mission,visibleMissions,i->{missionIndex=i;bindSakura();}));
        sakuraError=ui.text("",11,ERROR);
        sakura.fields.addView(sakuraError);
        sakuraSave=sakura.action("切换至所选任务",true,()->{});

        LinearLayout abyss=ui.card(root,"深渊");
        abyss.addView(ui.text("2.9 新版深渊调整暂未开放，待后续对齐",12,MUTED));
        TextView abyssSave=ui.button("保存深渊进度",true,()->{});
        ui.enabled(abyssSave,false);
        abyss.addView(abyssSave);
        if(compact) ui.padding(abyss,10,7);
        refresh();
    }

    private final class CoverPanel {
        final ImageView cover=new ImageView(e.activity);
        final LinearLayout fields=ui.column(), actions=ui.row();
        CoverPanel() {
            LinearLayout card=ui.column();
            card.setBackground(ui.shape(PANEL,LINE,11));
            card.setForeground(ui.shape(0,LINE,11));
            card.setClipToOutline(true);
            int stroke=Math.max(1,ui.px(1));
            card.setPadding(stroke,stroke,stroke,stroke);
            LinearLayout.LayoutParams cardSize=ui.size(-1,-2);
            cardSize.bottomMargin=ui.px(7);
            root.addView(card,cardSize);
            FrameLayout artworkArea=new FrameLayout(e.activity);
            cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
            artworkArea.addView(cover,new FrameLayout.LayoutParams(ui.px(coverWidth),-1,Gravity.RIGHT));
            View fade=new View(e.activity);
            fade.setBackground(new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,new int[]{PANEL,0xa0182231,0x00182231}));
            artworkArea.addView(fade,new FrameLayout.LayoutParams(ui.px(coverWidth),-1,Gravity.RIGHT));
            View bottom=new View(e.activity);
            bottom.setBackground(new GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP,new int[]{PANEL,0x00182231}));
            artworkArea.addView(bottom,new FrameLayout.LayoutParams(ui.px(coverWidth),ui.px(29),Gravity.RIGHT|Gravity.BOTTOM));
            ui.padding(fields,11,compact?5:9);
            artworkArea.addView(fields,new FrameLayout.LayoutParams(ui.px(216),-1,Gravity.LEFT));
            card.addView(artworkArea,ui.size(-1,upper));
            actions.setGravity(Gravity.RIGHT|Gravity.CENTER_VERTICAL);
            ui.padding(actions,8,5);
            card.addView(actions,ui.size(-1,compact?34:40));
        }
        TextView action(String label,boolean primary,Runnable run) {
            if(actions.getChildCount()>0) ui.space(actions,4);
            TextView button=ui.button(label,primary,run);
            actions.addView(button);
            return button;
        }
    }

    private LinearLayout field(LinearLayout parent,String label) {
        LinearLayout row=ui.row();
        row.addView(ui.text(label,14,TEXT));
        ui.space(row,5);ui.space(parent,compact?2:4);parent.addView(row);
        return row;
    }

    private TextView selector(LinearLayout panel,String label) {
        LinearLayout row=field(panel,label);
        TextView button=ui.choice("");
        button.setMaxLines(1);
        button.setEllipsize(android.text.TextUtils.TruncateAt.END);
        row.addView(button,ui.size(-2,compact?24:29));
        return button;
    }

    private void select(TextView view,List<JSONObject> options,IntConsumer action) {
        List<String> names=new ArrayList<>();
        for(JSONObject entry:options) names.add(name(entry));
        if(!names.isEmpty()) ui.choose(view,names,action::accept);
    }

    private void setExternal(boolean value) {
        if(external==value) return;
        external=value;stageIndex=0;bindChapter();
    }

    private List<JSONObject> stagesFor(int index,int difficulty) {
        if(external) return list(m.extraChapters.get(index).optJSONArray("stages"));
        int chapterId=id(chapters.get(index));
        List<JSONObject> rows=new ArrayList<>();
        for(JSONObject row:m.mainStages)
            if(row.optInt("chapter")==chapterId&&row.optInt("difficulty")==difficulty) rows.add(row);
        return rows;
    }

    private void bindChapter() {
        ui.style(main,!external);ui.style(extra,external);
        JSONObject current=external?m.extraChapters.get(extraIndex):chapters.get(mainIndex);
        showText(chapter,name(current)+"  ⌄");
        difficultyRow.setVisibility(external?View.GONE:View.VISIBLE);
        showText(difficulty,DIFFICULTIES.get(diff-1)+"  ⌄");
        String cover=external?current.optString("cover"):obj(m.data,"chapterCovers").optString(key(id(current)));
        e.art.bind(chapterArt,cover,false,ui.px(upper));
        visibleStages=stagesFor(external?extraIndex:mainIndex,diff);
        stageIndex=Math.max(0,Math.min(stageIndex,visibleStages.size()-1));
        bindStage();
    }

    private void bindStage() {
        boolean hasStages=!visibleStages.isEmpty();
        ui.enabled(stage,hasStages);ui.enabled(unlockStage,hasStages);ui.enabled(maxChapter,hasStages);
        if(!hasStages) { showText(stage,"暂无关卡");showText(state,"本地 2.9 配置未提供本章关卡关联");return; }
        JSONObject selected=visibleStages.get(stageIndex);
        showText(stage,name(selected)+"  ⌄");
        int stars=m.stages().optInt(key(id(selected)),-1);
        showText(state,stars<0?"未解锁":"已解锁 · "+stars+" 星");
    }

    private void applyStages(int action) {
        if(visibleStages.isEmpty()) return;
        List<JSONObject> affected=new ArrayList<>();
        if(action==2) {
            if(external) for(JSONObject chapter:m.extraChapters) affected.addAll(list(chapter.optJSONArray("stages")));
            else affected.addAll(m.mainStages);
        } else if(action==1) affected.addAll(visibleStages);
        String title=(external?"外传":"主线")+" · "+(action==0?"解锁到所选关卡":action==1?"本章全满星":"全部满星");
        List<JSONObject> ops=new ArrayList<>();
        if(action==0) {
            ops.add(AccountView.operation("story_unlock","stage_id",id(visibleStages.get(stageIndex))));
        } else {
            Set<Integer> ids=new HashSet<>();
            for(JSONObject row:affected) ids.add(id(row));
            Set<String> groups=new HashSet<>();
            for(JSONObject row:list(m.serverCatalog.optJSONArray("stages"))) {
                if(!ids.contains(id(row))) continue;
                int chapter=row.optInt("editor_chapter_id"), difficulty=row.optInt("difficulty");
                String kind=row.optString("kind");
                if(groups.add(kind+":"+chapter+":"+difficulty))
                    ops.add(AccountView.operation("story_max_stars","kind",kind,"chapter_id",chapter,"difficulty",difficulty));
            }
        }
        e.apply(title,ops);
    }

    private void bindSakura() {
        showText(cycle,"第 "+cycleIndex+" 轮回  ⌄");
        visibleMissions=new ArrayList<>();
        for(JSONObject mission:missions) if(mission.optInt("cycle")==cycleIndex) visibleMissions.add(mission);
        missionIndex=Math.max(0,Math.min(missionIndex,visibleMissions.size()-1));
        showText(mission,visibleMissions.isEmpty()?"无任务":name(visibleMissions.get(missionIndex))+"  ⌄");
        ui.enabled(mission,!visibleMissions.isEmpty());
        bindAvailability(sakuraSave,sakuraError,"当前仅可查看樱色轮回任务",false);
        String path=obj(obj(m.data,"sakuraEntryCovers"),key(cycleIndex)).optString("file");
        e.art.bind(sakuraArt,path,false,ui.px(upper));
    }

    private void bindAvailability(TextView action,TextView hint,String blocker,boolean valid) {
        showText(hint,blocker);
        hint.setVisibility(blocker.isEmpty()?View.GONE:View.VISIBLE);
        ui.enabled(action,valid&&blocker.isEmpty());
    }

    void refresh() {
        bindChapter();
        int savedMission=m.current.optInt("sakura");
        JSONObject world=m.current.optJSONObject("openworld_data");
        int savedCycle=world==null?1:world.optInt("cycle",1);
        cycleIndex=Math.max(1,Math.min(4,savedCycle));
        for(JSONObject task:missions) if(id(task)==savedMission) { cycleIndex=task.optInt("cycle",cycleIndex); break; }
        missionIndex=0;
        bindSakura();
        for(int i=0;i<visibleMissions.size();i++) {
            int missionId=id(visibleMissions.get(i));
            if(missionId==savedMission || (savedMission==0 && world!=null
                    && !contains(world.optJSONArray("finish_story_id_list"),missionId))) {
                missionIndex=i;
                break;
            }
        }
        bindSakura();
    }
}

