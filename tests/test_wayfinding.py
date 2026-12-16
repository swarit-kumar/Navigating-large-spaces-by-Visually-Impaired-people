import json, tempfile, time, unittest
from pathlib import Path
from services.natural_navigation_service import NaturalNavigationService
from services.natural_landmark_service import LandmarkState
from navigation.destination_voice import search_voice

class WayfindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'connections.json'
        self.path.write_text(json.dumps({'areas':{
            'A':{'floor':'1','neighbors':['J']},
            'J':{'floor':'1','neighbors':['A','S'],'transitions':{'S':{'by_approach':{'A':'Turn left toward stairs.'}}}},
            'S':{'floor':'1','neighbors':['J','U'],'transitions':{'U':{'kind':'stairs'}}},
            'U':{'floor':'2','neighbors':['S'],'transitions':{'S':{'kind':'stairs'}}}},
            'tags':{'9':{'area':'U','location':'Office'}},
            'destinations':{'A301':{'area':'U','tag_id':9,'label':'A301','aliases':['301']}}}))
        self.nav=NaturalNavigationService(self.path);self.s=LandmarkState()
        self.s.destination=self.nav.select_destination({'id':'A301'})
    def see(self,area=None,tag=None,status='VISIBLE'):
        self.s.april={'status':status,'best_tag_id':tag};self.s.april_at=time.monotonic()
        self.nav.observe(self.s,{'stable_landmark':area,'confirmed_this_frame':bool(area)},self.s.april)
    def test_route_and_turn(self):
        self.see('A'); self.assertEqual(self.nav.update(self.s)['route'],['A','J','S','U'])
        self.see('J'); self.assertEqual(self.nav.update(self.s)['instruction'],'Turn left toward stairs.')
    def test_no_guessed_turn_on_initial_junction(self):
        self.see('J');self.assertIn('direction is not configured',self.nav.update(self.s)['instruction'])
    def test_floor_transition_and_confirmation(self):
        self.see('S');self.assertEqual(self.nav.update(self.s)['type'],'FLOOR_TRANSITION')
        self.assertEqual(self.s.current_area,'S');self.see('U');self.assertEqual(self.s.current_area,'U')
    def test_no_unmapped_floor_shortcut(self):
        self.nav.areas['S']['transitions']={};self.assertEqual(self.nav.shortest_path('A','U'),[])
    def test_wrong_landmark_rejected_tag_corrects(self):
        self.see('A'); self.see('U');self.assertEqual(self.s.current_area,'A')
        self.assertEqual(self.nav.update(self.s)['type'],'VERIFY_LOCATION')
        self.see(tag=9);self.assertEqual(self.s.current_area,'A')
        self.see(tag=9);self.assertEqual(self.s.current_area,'U');self.assertTrue(self.nav.update(self.s)['arrived'])
        self.see('A');self.assertEqual(self.s.current_area,'U')
    def test_arrival_persists_after_tag_leaves_view(self):
        self.see(tag=9);self.see(tag=9);self.assertTrue(self.nav.update(self.s)["arrived"])
        self.see();self.assertTrue(self.nav.update(self.s)["arrived"])
    def test_hold_never_corrects_or_arrives(self):
        self.see('A');self.see(tag=9,status='HOLD');self.see(tag=9,status='HOLD')
        self.assertEqual(self.s.current_area,'A');self.assertFalse(self.nav.update(self.s)['arrived'])
    def test_missed_tag_resets_confirmation(self):
        self.see(tag=9);self.see();self.see(tag=9);self.assertIsNone(self.s.current_area)
    def test_stale_location_and_arrival(self):
        self.see('U');self.s.location_at-=10;self.assertEqual(self.nav.update(self.s)['type'],'RELOCALIZE')
    def test_voice_catalog(self):
        for q in ['A301','A 301','room 301']:
            nodes,kind=search_voice(q,self.nav.catalog());self.assertEqual(kind,'exact');self.assertEqual(nodes[0]['id'],'A301')
        self.assertEqual(search_voice('A30',self.nav.catalog())[1],'not_found')
    def test_reload_invalid_is_atomic(self):
        self.path.write_text('{"areas":{"X":{"neighbors":["missing"]}}}')
        with self.assertRaises(ValueError):self.nav.reload()
        self.assertIn('A',self.nav.areas)
if __name__=='__main__':unittest.main()
