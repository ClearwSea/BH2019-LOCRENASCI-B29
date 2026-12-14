import unittest
from test_main_story_drops import MainStoryDropTests as Existing
from modules29 import avatar_equip, core_skills, presets_gm, p9_growth, init_compat, router
from game29 import CODEC as c
from save29 import Save


def wire(*values):
    return b''.join(c.field(i,x) for i,x in enumerate(values,1))


class Core63(unittest.TestCase):
    setup_context=Existing.setUp

    def setUp(self):
        self.setup_context()
        self.sv=self.ctx.save
        presets_gm.apply_full_preset(self.sv)
        self.state=self.sv.reload()
        self.hero=next(a for a in self.state['avatars'] if a['id']==203)
        self.hero.update(star=5,artifact=dict(id=203,level=1,switch_on=True))
        self.state['materials']=[dict(id=8212,num=267),dict(id=8211,num=20)]
        self.sv.commit()

    def test_switch_upgrade_relogin(self):
        self.assertTrue(router.NOTIFICATIONS[1776](self.sv,c.field(1,4)+c.field(4,wire(203,0)),c,{}))
        self.assertEqual(p9_growth.artifact_level_up(self.sv,wire(203,203),c,self.ctx.catalog)[2],0)
        sv=Save(self.path)
        out=init_compat.dispatch(1775,sv,wire(4),c,self.fail,self.ctx.catalog)
        self.assertEqual(c.decode(c.decode(out[1])[5][0]),{1:[203],2:[0]})
        self.assertTrue(router.NOTIFICATIONS[1776](sv,c.field(1,4)+c.field(4,wire(203,1)),c,{}))
        self.assertTrue(next(a for a in sv.reload()['avatars'] if a['id']==203)['artifact']['switch_on'])

    def test_update_waits_for_settings_reply(self):
        import socket, threading, frame29
        from test_server29 import CAPTURE, recv_packet, s
        http,tcp=s.start(self.root,self.path,0,0)
        http.server_close()
        thread=threading.Thread(target=tcp.serve_forever,daemon=True)
        thread.start()
        try:
            with socket.create_connection(tcp.server_address,timeout=2) as sock:
                for packet,cmd in ((CAPTURE.read_bytes()[:388],5),(frame29.pack(6),7)):
                    sock.sendall(packet)
                    self.assertEqual(recv_packet(sock)['header']['cmd'],cmd)
                for enabled in (0,1):
                    req=c.field(1,4)+c.field(4,wire(203,enabled))
                    sock.sendall(frame29.pack(1776,req))
                    rsp=recv_packet(sock)
                    self.assertEqual(rsp['header']['cmd'],1777)
                    self.assertEqual(c.decode(bytes.fromhex(rsp['body_hex'])),
                                     {1:[1],2:[4],5:[wire(203,enabled)]})
        finally:
            tcp.shutdown()
            tcp.server_close()
            thread.join()

    def test_legacy_merge(self):
        for sub, row in core_skills.artifact_rows().items():
            if not row['skillId']:
                continue
            self.hero['skill_list']=[dict(skill_id=sid,sub_skill_list=[dict(sub_skill_id=sub,level=level)])
                for sid,level in ((row['skillId'],1),(row['ArtifactSkillID'],2))]
            core_skills.normalize(self.state)
            core_skills.normalize(self.state)
            self.assertEqual(len(self.hero['skill_list']),1)
            self.assertEqual(self.hero['skill_list'][0]['sub_skill_list'][0]['level'],2)

    def test_shared_cost(self):
        for sid in (71,71,401):
            self.assertEqual(avatar_equip.skill_up(self.sv,wire(203,sid,701),c,self.ctx.catalog)[2],0)
        a=next(a for a in Save(self.path).reload()['avatars'] if a['id']==203)
        self.assertEqual(len(a['skill_list']),1)
        self.assertEqual(a['skill_list'][0]['sub_skill_list'][0]['level'],3)
        self.assertEqual([(g['skill_id'],g['sub_skill_list'][0]['level'])
                          for g in core_skills.display_groups(a)],[(71,3),(401,3)])
        self.assertEqual(len(a['skill_list']),1)
        self.assertEqual(self.sv.reload()['main']['skill_point'],42)

    def test_subskill_switch(self):
        a=next(a for a in self.state['avatars'] if a['id']==103)
        a['skill_list']=[dict(skill_id=31,sub_skill_list=[dict(sub_skill_id=i,level=1) for i in (301,302)])]
        self.sv.commit()
        for sub,code in ((301,5),(302,0)):
            self.assertEqual(router.dispatch(253,self.sv,wire(103,31,sub),c,self.ctx.catalog)[2],code)
        a=next(a for a in Save(self.path).reload()['avatars'] if a['id']==103)
        self.assertTrue(a['skill_list'][0]['sub_skill_list'][1]['is_mask'])
del Existing
