import unittest
from types import SimpleNamespace
import infuse_title as app

class QuickTimeTest(unittest.TestCase):
    def test_repair_stale_title(self):
        pack = app.pack
        title = '解説'
        raw = title.encode()
        handler = pack(b'hdlr', bytes(8)+b'soun'+bytes(12)+raw+b'\0')
        tags = pack(b'name', raw) + pack(app.TITLE, b'\x00\x06U\xc4'+raw)
        tags += pack(b'titl', bytes(4)+b'U\xc4Stereo\0')
        track = pack(b'trak', pack(b'mdia', handler)+pack(b'udta', tags))
        data = pack(b'moov', track)
        moov = app.Box(b'moov', 0, 8, len(data))
        args = SimpleNamespace(set_title=[title],title=None,list=False)
        changes = app.plan_titles(data, list(app.audio_tracks(data,moov)),args)
        self.assertEqual(len(changes),1)
        edited = app.apply_titles(data,moov,changes)
        self.assertNotIn(b'Stereo',edited)
        self.assertEqual(edited.count(b'titl'),1)
        self.assertIn(b'titl'+bytes(4)+b'U\xc4'+raw+b'\0',edited)

    def test_blank_edit(self):
        pack = app.pack
        def track(tags):
            handler = pack(b'hdlr', bytes(8)+b'soun'+bytes(12)+b'Original'+bytes(1))
            return pack(b'trak', pack(b'mdia', handler)+pack(b'udta', tags))
        named = pack(b'name', b'Stereo')
        existing = named + pack(app.TITLE, b'\x00\x04U\xc4Keep')
        data = pack(b'moov', track(named)+track(existing)+track(b'')+track(named))
        moov = app.Box(b'moov', 0, 8, len(data))
        args = SimpleNamespace(set_title=['','','','解説'],title=None,list=False)
        changes = app.plan_titles(data, list(app.audio_tracks(data,moov)), args)
        edited = app.apply_titles(data,moov,changes)
        tracks = list(app.audio_tracks(edited,app.Box(b'moov',0,8,len(edited))))
        self.assertEqual([app.labels(edited,t).get(app.TITLE) for t,h in tracks],
                         ['Stereo','Keep',None,'解説'])
        self.assertEqual([h for t,h in tracks], ['Original']*3+['解説'])
