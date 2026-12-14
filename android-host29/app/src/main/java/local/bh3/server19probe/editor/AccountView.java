package local.bh3.server19probe.editor;

import java.util.*;
import org.json.*;
import static local.bh3.server19probe.editor.SaveModel.*;

final class AccountView {
    private static final String[] VIEW_FIELDS={"lv","hcoin","scoin","stamina","friends","skill","skillLimit","capacity"};
    private static final String[] MAIN_FIELDS={"level","hcoin","scoin","stamina","friends_point","skill_point","skill_point_limit","equipment_size_limit"};
    private static final String[] LOADOUT={"weapon_unique_id","stigmata_unique_id_1","stigmata_unique_id_2","stigmata_unique_id_3"};

    static JSONObject operation(String op,Object...fields) {
        JSONObject result=new JSONObject();
        put(result,"op",op);
        for(int i=0;i<fields.length;i+=2) put(result,(String)fields[i],fields[i+1]);
        return result;
    }

    static JSONObject project(SaveModel model,JSONObject account,String title) throws JSONException {
        JSONObject result=new JSONObject(), captain=obj(result,"captain");
        JSONObject main=account.getJSONObject("main");
        put(result,"name",title);
        put(captain,"uid",account.getLong("uid"));
        put(captain,"nickname",main.optString("nickname"));
        put(captain,"signature",main.optString("self_desc"));
        for(int i=0;i<VIEW_FIELDS.length;i++) put(captain,VIEW_FIELDS[i],main.optLong(MAIN_FIELDS[i]));
        int last=0;
        for(String kind:new String[]{"weapon","stigmata"}) {
            for(JSONObject row:list(account.optJSONArray(kind+"_list"))) {
                int instance=row.getInt("unique_id"), item=row.getInt("id");
                last=Math.max(last,instance);
                JSONObject gear=obj(obj(result,"bag"),key(instance));
                put(gear,"id",item);
                put(gear,"max",false);
                put(gear,"lv",row.optInt("level",1));
                put(gear,"exp",row.optInt("exp"));
                put(gear,"locked",row.optBoolean("is_protected",row.optInt("is_protected")!=0));
                ensureGearMetadata(model,kind,item);
            }
        }
        put(result,"nextGear",last+1);
        for(JSONObject row:list(account.optJSONArray("avatar_list"))) {
            JSONObject avatar=obj(obj(result,"avatars"),key(row.getInt("avatar_id")));
            int star=row.optInt("star");
            put(avatar,"unlocked",star>0);
            put(avatar,"rank",RANKS[Math.max(0,Math.min(star,RANKS.length-1))]);
            put(avatar,"lv",row.optInt("level",1));
            put(avatar,"heart",row.optInt("touch_goodfeel"));
            put(avatar,"costume",row.optInt("dress_id"));
            for(int i=0;i<LOADOUT.length;i++) put(avatar,"slot"+i,star>0?row.optInt(LOADOUT[i]):0);
            for(JSONObject skill:list(row.optJSONArray("skill_list")))
                for(JSONObject sub:list(skill.optJSONArray("sub_skill_list")))
                    put(obj(avatar,"skills"),key(sub.optInt("sub_skill_id")),sub.optInt("level"));
            JSONArray dresses=row.optJSONArray("dress_list");
            if(dresses!=null) for(int i=0;i<dresses.length();i++)
                put(obj(result,"dresses"),key(dresses.optInt(i)),true);
        }
        JSONArray owned=account.optJSONArray("has_got_item_id_list");
        if(owned!=null) for(int i=0;i<owned.length();i++) {
            int id=owned.optInt(i);
            JSONObject item=model.item(id);
            if(item!=null && "服装".equals(item.optString("cat"))) put(obj(result,"dresses"),key(id),true);
        }
        for(JSONObject row:list(account.optJSONArray("material_list"))) {
            JSONObject materials=obj(result,"material");
            String id=key(row.optInt("id"));
            put(materials,id,materials.optLong(id)+row.optLong("num"));
        }
        for(JSONObject meta:list(model.serverCatalog.optJSONArray("avatardata"))) {
            int fragment=meta.optInt("avatarFragmentID");
            if(fragment==0) continue;
            for(JSONObject avatar:list(account.optJSONArray("avatar_list"))) {
                if(avatar.optInt("avatar_id")!=meta.optInt("avatarID")) continue;
                if(!obj(result,"material").has(key(fragment)))
                    put(obj(result,"material"),key(fragment),avatar.optLong("fragment"));
                break;
            }
        }
        for(JSONObject row:list(account.optJSONArray("stage_list"))) {
            JSONArray challenges=row.optJSONArray("challenge_index_list");
            put(obj(result,"stages"),key(row.optInt("id")),challenges==null?0:challenges.length());
        }
        for(String field:new String[]{"openworld_data","openworld_runtime","openworld_editor_skipped","endless_runtime"})
            if(account.has(field)) put(result,field,account.opt(field));
        JSONObject world=account.optJSONObject("openworld_data");
        if(world!=null) {
            List<JSONObject> current=list(world.optJSONArray("cur_story_list"));
            if(!current.isEmpty()) put(result,"sakura",current.get(0).optInt("story_id"));
        }
        JSONObject abyss=account.optJSONObject("endless_runtime");
        put(result,"abyssGroup",abyss==null?1:abyss.optInt("group",1));
        put(result,"abyssFloor",abyss==null?1:abyss.optInt("progress")+1);
        for(int i=3;i<=5;i++) {
            JSONObject cabin=obj(obj(result,"cabins"),key(i));
            put(cabin,"lv",1);
            put(cabin,"grade",1);
        }
        for(JSONObject row:list(account.optJSONArray("cabin_list"))) {
            JSONObject cabin=obj(obj(result,"cabins"),key(row.optInt("type")));
            put(cabin,"lv",row.optInt("level",1));
            put(cabin,"grade",row.optInt("extend_grade",1));
        }
        return result;
    }

    static void ensureGearMetadata(SaveModel model,String kind,int id) {
        if(model.item(id)!=null) return;
        int root=obj(model.data,"gearRoots").optInt(key(id));
        JSONObject known=model.item(root);
        JSONObject item=known==null?new JSONObject():copy(known);
        put(item,"id",id);
        put(item,"gear",true);
        String category=kind.equals("weapon")?"武器":"圣痕";
        put(item,"cat",category);
        if(known==null) put(item,"name",category+" "+id);
        if(known!=null) for(JSONObject form:model.gearForms(known)) {
            if(form.optInt("ID")!=id) continue;
            put(item,"stars",form.optInt("rarity"));
            put(item,"initialLevel",form.optInt("maxLv",1));
            break;
        }
        for(JSONObject row:list(model.serverCatalog.optJSONArray(kind+"data"))) {
            if(row.optInt("ID")!=id) continue;
            if(row.has("rarity")&&!item.has("stars")) put(item,"stars",row.optInt("rarity"));
            put(item,"baseType",row.optInt("baseType"));
            put(item,"initialLevel",row.optInt("maxLv",1));
            put(item,"initialExpType",row.optInt("expType"));
            break;
        }
        model.items.put(id,item);
    }

    static List<JSONObject> operations(SaveModel model,JSONObject before,JSONObject after) {
        List<JSONObject> ops=new ArrayList<>();
        JSONObject captain=operation("captain");
        boolean cabinChanged=false;
        for(int id=3;id<=5;id++) {
            JSONObject old=row(before,"cabins",id), next=row(after,"cabins",id);
            if(different(old,next,"lv")||different(old,next,"grade")) {
                cabinChanged=true;
                ops.add(operation("cabin","cabin_type",id,"level",next.optInt("lv"),"extend_grade",next.optInt("grade")));
            }
        }
        for(int i=0;i<VIEW_FIELDS.length;i++) {
            String key=VIEW_FIELDS[i];
            if(cabinChanged && "skillLimit".equals(key)) continue;
            if(different(obj(before,"captain"),obj(after,"captain"),key))
                put(captain,MAIN_FIELDS[i],obj(after,"captain").optLong(key));
        }
        if(captain.length()>1) ops.add(0,captain);
        for(String id:keys(obj(before,"dresses"),obj(after,"dresses"))) {
            boolean owned=obj(after,"dresses").optBoolean(id);
            if(owned!=obj(before,"dresses").optBoolean(id))
                ops.add(operation("costume","dress_id",Integer.parseInt(id),"owned",owned));
        }
        for(String id:keys(obj(before,"material"),obj(after,"material"))) {
            long count=obj(after,"material").optLong(id);
            if(count==obj(before,"material").optLong(id)) continue;
            int item=Integer.parseInt(id);
            JSONObject op=operation("material","id",item,"num",count);
            for(JSONObject meta:list(model.serverCatalog.optJSONArray("avatardata"))) {
                if(meta.optInt("avatarFragmentID")!=item) continue;
                op=operation("avatar","avatar_id",meta.optInt("avatarID"),"fragment",count);
                break;
            }
            ops.add(op);
        }
        Set<Integer> changedAvailability=new HashSet<>();
        for(JSONObject meta:model.avatars) {
            int id=id(meta);
            JSONObject old=row(before,"avatars",id), next=row(after,"avatars",id);
            JSONObject avatar=operation("avatar","avatar_id",id);
            boolean unlock=next.optBoolean("unlocked");
            if(unlock!=old.optBoolean("unlocked")) changedAvailability.add(id);
            if(changedAvailability.contains(id)||different(old,next,"rank"))
                put(avatar,"star",unlock?Arrays.asList(RANKS).indexOf(next.optString("rank")):0);
            if(unlock && different(old,next,"lv")) put(avatar,"level",next.optInt("lv",1));
            if(unlock && different(old,next,"heart")) put(avatar,"touch_goodfeel",next.optInt("heart"));
            if(avatar.length()>2) ops.add(avatar);
            if(unlock && different(old,next,"costume"))
                ops.add(operation("costume","avatar_id",id,"equip",next.optInt("costume")));
            if(unlock) for(JSONObject skill:list(obj(model.data,"skills").optJSONArray(key(id)))) {
                for(JSONObject sub:list(skill.optJSONArray("subs"))) {
                    int subId=id(sub);
                    int current=obj(old,"skills").optInt(key(subId));
                    int target=next.optBoolean("skillsMax")?sub.optInt("max"):obj(next,"skills").optInt(key(subId));
                    if(target>0 && target!=current)
                        ops.add(operation("skill","avatar_id",id,"skill_id",id(skill),"sub_skill_id",subId,"level",target));
                }
            }
        }
        equipment(model,before,after,changedAvailability,ops);
        if(different(before,after,"sakura")) {
            int target=after.optInt("sakura");
            ops.add(operation("sakura_set_part","cycle",obj(model.data,"sakuraMain").optInt(key(target)),"story_id",target));
        }
        return ops;
    }

    private static void equipment(SaveModel model,JSONObject before,JSONObject after,
                                  Set<Integer> changedAvailability,List<JSONObject> ops) {
        JSONObject oldBag=obj(before,"bag"), newBag=obj(after,"bag");
        Set<Integer> starterGear=new HashSet<>();
        for(int id:changedAvailability) {
            int starter=row(after,"avatars",id).optInt("slot0");
            if(starter>0 && !oldBag.has(key(starter))) starterGear.add(starter);
        }
        for(String key:keys(oldBag,newBag)) {
            int uid=Integer.parseInt(key);
            if(starterGear.contains(uid)) continue;
            JSONObject old=oldBag.optJSONObject(key), gear=newBag.optJSONObject(key);
            if(gear==null) {
                ops.add(operation("equipment_delete","unique_id",uid));
            } else if(old==null) {
                JSONObject item=model.gearMeta(gear);
                JSONObject op=operation("equipment_add","id",id(item),"kind","武器".equals(item.optString("cat"))?"weapon":"stigmata",
                        "maxed",gear.optBoolean("max"),"level",gear.optInt("lv"),
                        "exp",gear.optInt("exp"),"is_protected",gear.optBoolean("locked"),"new_slot_ref",uid);
                ops.add(op);
            } else if(different(old,gear,"id")||different(old,gear,"lv")||different(old,gear,"exp")||different(old,gear,"locked")) {
                ops.add(operation("equipment_edit","unique_id",uid,"id",id(gear),"level",gear.optInt("lv"),
                        "exp",gear.optInt("exp"),"is_protected",gear.optBoolean("locked")));
            }
        }
        Set<Integer> exchanged=new HashSet<>();
        List<JSONObject> equips=new ArrayList<>();
        for(JSONObject avatar:model.avatars) {
            int id=id(avatar);
            if(changedAvailability.contains(id)) continue;
            JSONObject old=row(before,"avatars",id), next=row(after,"avatars",id);
            for(int slot=0;slot<LOADOUT.length;slot++) {
                int previous=old.optInt("slot"+slot), target=next.optInt("slot"+slot);
                if(previous==target || (target==0 && !newBag.has(key(previous)))) continue;
                if(slot==0) {
                    if(exchanged.contains(id)) continue;
                    for(JSONObject other:model.avatars) {
                        int second=id(other);
                        if(second==id || target<=0) continue;
                        if(row(before,"avatars",second).optInt("slot0")==target
                                && row(after,"avatars",second).optInt("slot0")==previous) {
                            ops.add(operation("equipment_exchange","avatar_id_1",id,"avatar_id_2",second));
                            exchanged.add(id);
                            exchanged.add(second);
                            break;
                        }
                    }
                    if(exchanged.contains(id)) continue;
                }
                JSONObject equip=operation("equipment_equip","avatar_id",id,"slot",slot+1,"unique_id",target);
                if(target==0) ops.add(equip);
                else equips.add(equip);
            }
        }
        ops.addAll(equips);
    }

    static Set<Integer> equipmentIds(JSONObject account) {
        Set<Integer> ids=new HashSet<>();
        for(String kind:new String[]{"weapon_list","stigmata_list"})
            for(JSONObject item:list(account.optJSONArray(kind))) ids.add(item.optInt("unique_id"));
        return ids;
    }

    private static JSONObject row(JSONObject parent,String group,int id) {
        JSONObject table=parent.optJSONObject(group);
        JSONObject row=table==null?null:table.optJSONObject(key(id));
        return row==null?new JSONObject():row;
    }
    private static boolean different(JSONObject before,JSONObject after,String key) {
        return !Objects.equals(before.optString(key),after.optString(key));
    }
    private static Set<String> keys(JSONObject first,JSONObject second) {
        Set<String> keys=new LinkedHashSet<>();
        first.keys().forEachRemaining(keys::add);
        second.keys().forEachRemaining(keys::add);
        return keys;
    }
}
