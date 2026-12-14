package local.bh3.server19probe.editor;

import android.content.Context;
import java.io.*;
import java.nio.charset.StandardCharsets;
import org.json.*;
import java.util.*;

final class SaveModel {
    static final String[] SLOTS={"武器","圣痕·上","圣痕·中","圣痕·下"};
    static final String[] RANKS={"","B","A","S","SS","SSS"};
    static final long UINT=4294967295L;
    final JSONObject data, story;
    final List<JSONObject> catalog, avatars, mainStages, extraChapters;
    final Map<Integer,JSONObject> items=new LinkedHashMap<>();
    JSONObject serverCatalog;
    private final ArrayDeque<Revision> undo=new ArrayDeque<>();
    private final List<String> changes=new ArrayList<>();
    JSONObject current, saved;

    private static final class Revision {
        final JSONObject snapshot;
        final int count;
        Revision(JSONObject snapshot,int count) { this.snapshot=snapshot;this.count=count; }
    }

    SaveModel(Context activity, JSONObject loaded, String title) throws Exception {
        data=new JSONObject(readAsset(activity,"prototype-data.json"));
        story=new JSONObject(readAsset(activity,"story-data.json"));
        catalog=list(data.optJSONArray("catalog"));
        avatars=list(data.optJSONArray("valkyries"));
        mainStages=list(story.optJSONArray("stages"));
        extraChapters=list(data.optJSONArray("extra"));
        for(JSONObject item:catalog) {
            items.put(id(item),item);
        }
        serverCatalog=loaded.getJSONObject("catalog");
        saved=AccountView.project(this,loaded.getJSONObject("account"),title);
        current=copy(saved);
    }

    private static String readAsset(Context context,String path) throws IOException {
        try(InputStream in=context.getAssets().open(path); ByteArrayOutputStream out=new ByteArrayOutputStream()) {
            byte[] buffer=new byte[8192];
            for(int n;(n=in.read(buffer))!=-1;) out.write(buffer,0,n);
            return new String(out.toByteArray(),StandardCharsets.UTF_8).replaceFirst("^\uFEFF","");
        }
    }

    static List<JSONObject> list(JSONArray a) {
        List<JSONObject> rows=new ArrayList<>();
        if(a!=null) for(int i=0;i<a.length();i++) {
            JSONObject row=a.optJSONObject(i);
            if(row!=null) rows.add(row);
        }
        return rows;
    }
    static JSONObject copy(JSONObject o) {
        try { return new JSONObject(o.toString()); }
        catch(JSONException error) { throw new IllegalStateException(error); }
    }
    static JSONObject obj(JSONObject o,String key) {
        JSONObject child=o.optJSONObject(key);
        if(child==null) { child=new JSONObject(); put(o,key,child); }
        return child;
    }
    static void put(JSONObject o,String key,Object value) {
        try { o.put(key,value); }
        catch(JSONException error) { throw new IllegalArgumentException(error); }
    }
    static int id(JSONObject o) { return o.optInt("id"); }
    static String name(JSONObject o) { return o.optString("name"); }
    static String key(int n) { return Integer.toString(n); }
    static boolean contains(JSONArray a,int value) {
        if(a!=null) for(int i=0;i<a.length();i++) if(a.optInt(i)==value) return true;
        return false;
    }
    static boolean matches(String value,String query) {
        return value.toLowerCase(Locale.ROOT).contains(query.trim().toLowerCase(Locale.ROOT));
    }

    JSONObject captain() { return obj(current,"captain"); }
    JSONObject avatar(int id) { return obj(obj(current,"avatars"),key(id)); }
    JSONObject bag() { return obj(current,"bag"); }
    JSONObject material() { return obj(current,"material"); }
    JSONObject cabin(int id) { return obj(obj(current,"cabins"),key(id)); }
    JSONObject stages() { return obj(current,"stages"); }
    JSONObject gear(int instance) { return bag().optJSONObject(key(instance)); }
    JSONObject item(int id) { return items.get(id); }
    JSONObject gearMeta(JSONObject instance) { return item(id(instance)); }
    JSONObject owner(int instance) {
        for(JSONObject valk:avatars) {
            JSONObject record=avatar(id(valk));
            for(int slot=0;slot<SLOTS.length;slot++) if(record.optInt("slot"+slot)==instance) return valk;
        }
        return null;
    }
    int ownerSlot(int instance) {
        JSONObject owner=owner(instance);
        if(owner!=null) for(int i=0;i<SLOTS.length;i++) if(avatar(id(owner)).optInt("slot"+i)==instance) return i;
        return -1;
    }
    JSONObject avatarMeta(int id) { return obj(obj(data,"avatars"),key(id)); }
    int capLevel() { return captain().optInt("lv"); }
    int valkCap() { return obj(data,"captainCaps").optInt(key(capLevel()),80); }
    int capacityFloor(int level) { return 500+(level-1)*20; }

    int addGear(JSONObject save,JSONObject meta,boolean max) {
        int instance=save.optInt("nextGear",1);
        put(save,"nextGear",instance+1);
        JSONObject gear=obj(obj(save,"bag"),key(instance));
        put(gear,"id",id(meta));
        put(gear,"max",max);
        put(gear,"lv",max?meta.optInt("maxLevel",1):1);
        put(gear,"exp",0);
        put(gear,"locked",false);
        return instance;
    }

    List<JSONObject> gearForms(JSONObject item) {
        int target=id(item);
        int root=obj(data,"gearRoots").optInt(key(target),target);
        JSONArray normalized=obj(data,"gearForms").optJSONArray(key(root));
        if(normalized!=null) {
            List<JSONObject> rows=new ArrayList<>();
            for(JSONObject source:list(normalized)) {
                JSONObject row=copy(source);
                put(row,"ID",source.optInt("id"));
                put(row,"rarity",source.optInt("star"));
                rows.add(row);
            }
            return rows;
        }
        JSONArray table=serverCatalog.optJSONArray("武器".equals(item.optString("cat"))?"weapondata":"stigmatadata");
        Map<Integer,JSONObject> forms=new LinkedHashMap<>();
        for(JSONObject row:list(table)) forms.put(row.optInt("ID"),row);
        JSONObject current=forms.get(target);
        if(current==null) return Collections.emptyList();
        Map<Integer,Integer> previous=new HashMap<>();
        for(JSONObject row:forms.values()) {
            if(row.optInt("baseType")==current.optInt("baseType")
                    && row.optString("setID").equals(current.optString("setID"))) {
                previous.putIfAbsent(row.optInt("evoID"),row.optInt("ID"));
            }
        }
        Set<Integer> seen=new HashSet<>();
        int first=target;
        while(previous.containsKey(first) && seen.add(first)) first=previous.get(first);
        seen.clear();
        List<JSONObject> chain=new ArrayList<>();
        for(int form=first;forms.containsKey(form)&&seen.add(form);form=forms.get(form).optInt("evoID")) {
            JSONObject row=forms.get(form);
            if(row.optInt("baseType")!=current.optInt("baseType")
                    || !row.optString("setID").equals(current.optString("setID"))) break;
            chain.add(row);
        }
        return seen.contains(target)?chain:Collections.singletonList(current);
    }

    JSONObject starterWeapon(int avatar) {
        int id=avatarMeta(avatar).optInt("initialWeapon");
        JSONObject direct=items.get(id);
        return direct!=null?direct:items.get(obj(data,"gearRoots").optInt(key(id)));
    }

    void unlock(JSONObject save,JSONObject db,boolean max) {
        int id=id(db);
        JSONObject row=obj(obj(save,"avatars"),key(id));
        put(row,"unlocked",true);
        put(row,"lv",max?80:1);
        JSONObject meta=avatarMeta(id);
        put(row,"rank",max?"SSS":RANKS[meta.optInt("unlockStar",1)]);
        put(row,"skillsMax",max);
        JSONObject preferred=obj(obj(db,"advIds"),"superior");
        String[] names={"weapon","st1","st2","st3"};
        for(int slot=0;slot<SLOTS.length;slot++) {
            JSONObject piece=max?item(preferred.optInt(names[slot])):null;
            if(slot==0 && piece==null) piece=starterWeapon(id);
            put(row,"slot"+slot,piece==null?0:addGear(save,piece,max));
        }
    }

    void edit(String description,Runnable action) {
        undo.addLast(new Revision(copy(current),changes.size()));
        if(undo.size()>5) undo.removeFirst();
        action.run();
        changes.add(description);
    }
    boolean undo() {
        Revision old=undo.pollLast();
        if(old==null) return false;
        current=old.snapshot;
        while(changes.size()>old.count) changes.remove(changes.size()-1);
        return true;
    }
    void open(JSONObject snapshot) {
        current=copy(snapshot);
        changes.clear();
        undo.clear();
    }
    void accept(String label, JSONObject projected) {
        edit(label,()->current=projected);
    }

    List<String> changes() { return changes; }
    int undoCount() { return undo.size(); }
    int maxExp(JSONObject meta,boolean max,int level,int limit) {
        JSONArray table=obj(data,"equipmentExp").optJSONArray(key(level));
        int type=meta.optInt(max?"maxExpType":"initialExpType");
        return table==null?0:Math.max(0,table.optInt(type)-(level==limit?0:1));
    }
}

