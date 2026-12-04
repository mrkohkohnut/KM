import urllib.parse
"""Run: python test_app.py   (uses a throwaway data folder)"""
import io, json, os, re, shutil, sqlite3, tempfile, urllib.parse

os.environ["KM_DATA"] = tempfile.mkdtemp()
os.environ["ONLYOFFICE_JWT_SECRET"] = "test-secret"
import app as km

c = km.app.test_client()
post = lambda url, **data: c.post(url, data=data)

# first run: setup admin, then pick user
assert c.get("/").headers["Location"].endswith("/setup")
post("/setup", name="Admin", pin="1234")
assert post("/who", name="admin", pin="0000").status_code == 200  # wrong PIN stays on page
assert post("/who", name="admin", pin="1234").status_code == 302

# batch 0521 -> usernames batch + name
post("/admin/batch", batch="0521", names="Nic, sam\nAlex")
post("/admin/batch", batch="0521", names="nic")  # duplicate is skipped
names = [r[0] for r in sqlite3.connect(km.DB_PATH).execute("SELECT name FROM users WHERE batch_id='0521' ORDER BY name")]
post("/admin/batch", batch="Alpha", names="Nic")
assert sqlite3.connect(km.DB_PATH).execute("SELECT 1 FROM users WHERE name='alpha-nic' AND batch_id='alpha'").fetchone()
post("/admin/batch", batch="Team-2", names="Alex")
assert sqlite3.connect(km.DB_PATH).execute("SELECT 1 FROM users WHERE name='team-2-alex' AND batch_id='team-2'").fetchone()
assert names == ["0521-alex", "0521-nic", "0521-sam"], names  # group-name

post("/folders", name="Module 1"); post("/folders", name="Module 2")
# each folder gets an overview page that opens at the top of the folder and can't be deleted
assert b"Network diagram" in c.get("/folder/1").data
assert c.get("/page/1").headers["Location"].endswith("/folder/1")
assert post("/page/1/delete").status_code == 400
post("/page/1/edit", title="ignored", html='<p>Lab network</p><a href="/uploads/x/a.pdf">📎 a.pdf</a> <a href="https://example.com">vendor</a> <a href="javascript:alert(1)">bad</a>')
assert sqlite3.connect(km.DB_PATH).execute("SELECT title FROM pages WHERE id=1").fetchone()[0] == "Overview"
links = km.page_links(sqlite3.connect(km.DB_PATH).execute("SELECT html FROM pages WHERE id=1").fetchone()[0])
assert [(l["kind"], l["label"]) for l in links] == [("file", "a.pdf"), ("web", "vendor")], links
post("/admin/perm", folder_id="1", subject="batch:0521")  # whole batch edits Module 1
post("/admin/perm", folder_id="2", subject="0521-sam")      # only sam edits Module 2

assert b"0521-nic" in c.get("/who").data and b"0521" in c.get("/who").data  # name list by group

# trainee: no PIN needed
assert post("/who", name="0521-nic").status_code == 302
assert c.get("/admin").status_code == 403
assert post("/folder/1/new", title="Router setup", html="<p>Plug in the cable</p>").status_code == 302
assert post("/folder/2/new", title="Nope", html="x").status_code == 403  # nic can't edit Module 2
assert post("/folders", name="Mine").status_code == 403

# upload lands in data/uploads on the host; blocked where no rights
r = c.post("/upload", data={"folder_id": "1", "file": (io.BytesIO(b"PDFDATA"), "manual.pdf")})
url = r.get_json()["url"]
assert km.upload_path(url).read_bytes() == b"PDFDATA"
assert c.get(url).data == b"PDFDATA"
assert c.post("/upload", data={"folder_id": "2", "file": (io.BytesIO(b"x"), "a.txt")}).status_code == 403

# edit + history + restore
post("/page/3/edit", title="Router setup", html="<p>Plug in the blue cable</p>")
assert b"blue cable" in c.get("/page/3").data
assert b"blue" in c.get("/search?q=blue").data and b"Router setup" in c.get("/search?q=cable").data
post("/revision/4/restore")  # rev 1-2 = overviews, 3 = edit above, 4 = Router setup first save
assert b"blue" not in c.get("/page/3").data
assert any(m["title"] == "Module 1" for m in c.get("/links.json").get_json())

# admins can delete a folder with its overview and pages; trainees can't
post("/who", name="admin", pin="1234")
post("/folders", name="Old import")
old = sqlite3.connect(km.DB_PATH).execute("SELECT id FROM folders WHERE name='Old import'").fetchone()[0]
post(f"/folder/{old}/new", title="Old page", html="<p>zebra</p>")
post("/admin/perm", folder_id=str(old), subject="batch:0521")
post("/who", name="0521-nic")
assert post(f"/folder/{old}/delete").status_code == 403
post("/who", name="admin", pin="1234")
assert b"Delete this folder" in c.get(f"/folder/{old}").data
assert post(f"/folder/{old}/delete").status_code == 302
assert c.get(f"/folder/{old}").status_code == 404 and b"Old page" not in c.get("/search?q=zebra").data
assert not sqlite3.connect(km.DB_PATH).execute("SELECT 1 FROM pages WHERE folder_id=? UNION SELECT 1 FROM perms WHERE folder_id=?", (old, old)).fetchone()

# overview sections: each is saved on its own from the folder page, leaving the others as they were
post("/who", name="admin", pin="1234")
post("/folders", name="Sections")
sec = sqlite3.connect(km.DB_PATH).execute("SELECT id FROM folders WHERE name='Sections'").fetchone()[0]
page_html = c.get(f"/folder/{sec}").data
assert page_html.count(b'class="pen"') == 3 and b"Done by" in page_html and b"<h2>Resources</h2>" in page_html
assert page_html.index(b"<h2>Done by</h2>") < page_html.index(b"<h2>Resources</h2>") < page_html.index(b"Who can edit")  # side column
# cover picture: an image chosen per folder, stored with the overview's files; removable
assert c.post(f"/folder/{sec}/cover", data={"file": (io.BytesIO(b"x"), "notes.txt")}, content_type="multipart/form-data").status_code == 302
assert sqlite3.connect(km.DB_PATH).execute("SELECT cover FROM folders WHERE id=?", (sec,)).fetchone()[0] is None  # not an image
c.post(f"/folder/{sec}/cover", data={"file": (io.BytesIO(b"\x89PNG"), "team photo.png")}, content_type="multipart/form-data")
cover = sqlite3.connect(km.DB_PATH).execute("SELECT cover FROM folders WHERE id=?", (sec,)).fetchone()[0]
assert km.upload_path(cover) == km.UPLOADS / "Sections" / "Overview" / "Cover.png" and cover.encode() in c.get(f"/folder/{sec}").data
assert cover.encode() in c.get("/").data  # shown on the home page card
post(f"/folder/{sec}/cover", remove="1")
assert sqlite3.connect(km.DB_PATH).execute("SELECT cover FROM folders WHERE id=?", (sec,)).fetchone()[0] is None
# Resources: any file (e.g. a packet capture) or a link; stored as <folder>/Resources/<name>
c.post(f"/folder/{sec}/resources", data={"file": (io.BytesIO(b"\xd4\xc3\xb2\xa1"), "capture 1.pcap")}, content_type="multipart/form-data")
c.post(f"/folder/{sec}/resources", data={"file": (io.BytesIO(b"x"), "capture 1.pcap")}, content_type="multipart/form-data")
c.post(f"/folder/{sec}/resources", data={"title": "Wireshark docs", "url": "https://www.wireshark.org/docs/"})
c.post(f"/folder/{sec}/resources", data={"title": "bad", "url": "javascript:alert(1)"})
res = sqlite3.connect(km.DB_PATH).execute("SELECT kind, title, url FROM resources WHERE folder_id=? ORDER BY id", (sec,)).fetchall()
assert [(k, t_) for k, t_, _ in res] == [("file", "capture 1.pcap"), ("file", "capture 1.pcap"), ("link", "Wireshark docs")], res
assert km.upload_path(res[0][2]) == km.UPLOADS / "Sections" / "Resources" / "capture 1.pcap"
assert km.upload_path(res[1][2]) == km.UPLOADS / "Sections" / "Resources" / "capture 1 (2).pcap"  # same name: numbered
assert c.get(res[0][2]).data == b"\xd4\xc3\xb2\xa1"
page_html = c.get(f"/folder/{sec}").data
assert b"capture 1.pcap" in page_html and b"www.wireshark.org" in page_html
r = post(f"/folder/{sec}/section/people", html="<ul><li>0521nic</li></ul>")
assert r.get_json() == {"html": "<ul><li>0521nic</li></ul>"}
# Done by typed as lines, in capitals or with commas, is tidied into a list with initials and ranks
r = post(f"/folder/{sec}/section/people", people="ME4A KOH JUNYANG NICHOLAS\n\nME4A NG WEN ZE JASPER, CPT Alex Tan").get_json()["html"]
assert km.people_lines(r) == ["ME4A Koh Junyang Nicholas", "ME4A Ng Wen Ze Jasper", "CPT Alex Tan"], r
assert r.count('<span class="badge rank">ME4A</span>') == 2 and '<span class="badge rank">CPT</span>' in r  # rank beside each name
r = post(f"/folder/{sec}/section/people", people="ME4-2 TAN JING SHENG\nTAN WEI").get_json()["html"]
assert km.people_lines(r) == ["ME4-2 Tan Jing Sheng", "Tan Wei"] and '<span class="badge">TW</span>' in r  # no rank: initials
assert b'data-lines="ME4-2 Tan Jing Sheng' in c.get(f"/folder/{sec}").data
post(f"/folder/{sec}/section/people", html="<ul><li>0521nic</li></ul>")
post(f"/folder/{sec}/section/background", html="<p>Game studio</p>")
saved = km.overview_sections(sqlite3.connect(km.DB_PATH).execute(
    "SELECT html FROM pages WHERE folder_id=? AND is_readme=1", (sec,)).fetchone()[0])
assert saved["people"] == "<ul><li>0521nic</li></ul>" and saved["background"] == "<p>Game studio</p>" and saved["diagram"] == ""
# a diagram with several sheets is kept as one picture per sheet plus the .drawio file; anything else is dropped
sheets = ('<p>junk</p><div class="drawio-sheets" data-source="/uploads/n.drawio"><figure data-sheet="Full"><img data-drawio="1" src="/uploads/a.png" alt="Full"></figure>'
          '<figure data-sheet="SIP"><img data-drawio="1" src="/uploads/b.png" onerror="x()" alt="SIP"></figure><script>x()</script></div>')
assert post(f"/folder/{sec}/section/diagram", html=sheets).get_json()["html"] == (
    '<div class="drawio-sheets" data-source="/uploads/n.drawio"><figure data-sheet="Full"><img data-drawio="1" src="/uploads/a.png" alt="Full"></figure>'
    '<figure data-sheet="SIP"><img data-drawio="1" src="/uploads/b.png" alt="SIP"></figure></div>')
assert b'data-sheet="SIP"' in c.get(f"/folder/{sec}").data
assert b'class="pen remove"' in c.get(f"/folder/{sec}").data  # the remove button is there once a diagram exists
assert post(f"/folder/{sec}/section/diagram", html="").get_json() == {"html": ""}  # removing the diagram
assert b"Drop a .drawio file here" in c.get(f"/folder/{sec}").data
# the Network diagram section only ever holds draw.io diagrams: text sent to it is dropped
assert post(f"/folder/{sec}/section/diagram", html='<p>notes</p><p><img data-drawio="1" src="/uploads/d.png" alt="x"></p>').get_json() == \
    {"html": '<p><img data-drawio="1" src="/uploads/d.png" alt="x"></p>'}
assert post(f"/folder/{sec}/section/nope", html="x").status_code == 404
post("/who", name="0521-nic")
assert post(f"/folder/{sec}/section/people", html="x").status_code == 403
assert b'class="pen"' not in c.get(f"/folder/{sec}").data and b'class="who">0521nic' in c.get(f"/folder/{sec}").data
old = '<h2>Background</h2><p>Imported.</p><h2>Network diagram</h2><p>d</p><h2>Key contacts and links</h2><p>Nic</p><h2>Files</h2><p>f</p>'
assert km.overview_sections(old) == {"background": "<p>Imported.</p>", "diagram": "", "people": "<p>Nic</p>",
                                     "resources": "<h3>Files</h3><p>f</p>"}  # text in the diagram section is dropped

# Documentation and Slides: upload or start blank office files, open them in OnlyOffice, save new versions
post("/who", name="admin", pin="1234")
post("/folders", name="Docs")
dfid = sqlite3.connect(km.DB_PATH).execute("SELECT id FROM folders WHERE name='Docs'").fetchone()[0]
post("/admin/perm", folder_id=str(dfid), subject="0521-sam")
c.post(f"/folder/{dfid}/documents/doc", data={"file": (io.BytesIO(b"PK-docx"), "Report.docx")}, content_type="multipart/form-data")
c.post(f"/folder/{dfid}/documents/doc", data={"file": (io.BytesIO(b"MZ"), "tool.exe")}, content_type="multipart/form-data")
c.post(f"/folder/{dfid}/documents/slides", data={"blank": "1"})
docs = sqlite3.connect(km.DB_PATH).execute("SELECT id, kind, name FROM documents WHERE folder_id=? ORDER BY id", (dfid,)).fetchall()
assert [(k, n) for _, k, n in docs] == [("doc", "Report.docx"), ("slides", "Untitled presentation.pptx")], docs
report = docs[0][0]
page_html = c.get(f"/folder/{dfid}").data
assert b'class="card docs"' not in page_html and b'id="reflections"' not in page_html  # the folder page is just the overview
assert b"Report.docx" in page_html and b"Untitled presentation.pptx" in page_html  # listed in the left-hand tree
doc_view = c.get(f"/folder/{dfid}/doc").data
assert b'class="card docs"' in doc_view and b"Report.docx" in doc_view and b"New document" in doc_view
assert b"Untitled presentation.pptx" in c.get(f"/folder/{dfid}/slides").data and c.get(f"/folder/{dfid}/nope").status_code == 404
assert page_html.count(b'class="tree-folder"') >= 1 and b'href="/document/' in page_html  # files listed in the left-hand tree
config = json.loads(re.search(rb'id="office-config">(.*?)</script>', c.get(f"/document/{report}").data).group(1))
assert config["editorConfig"]["mode"] == "edit" and km.jwt_decode(config["token"])["document"]["key"] == config["document"]["key"]
file_url = urllib.parse.urlsplit(config["document"]["url"])
assert c.get(f"{file_url.path}?t=wrong").status_code == 403
assert c.get(f"{file_url.path}?{file_url.query}").data == b"PK-docx"
cb = urllib.parse.urlsplit(config["editorConfig"]["callbackUrl"])
cb_url = f"{cb.path}?{cb.query}"
assert c.post(cb_url, json={"status": 1, "token": km.jwt_encode({"status": 1})}).get_json() == {"error": 0}
assert c.post(cb_url, json={"status": 2, "url": "http://x/y", "token": "forged"}).status_code == 403
class FakeResponse(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass
fetched = []
km.urllib.request.urlopen = lambda url, timeout: fetched.append(url) or FakeResponse(b"PK-edited")
saved = {"status": 2, "url": "http://192.168.1.10:8081/cache/files/abc/output.docx?md5=1", "users": ["0521-sam"]}
assert c.post(cb_url, headers={"Authorization": "Bearer " + km.jwt_encode({"payload": saved})}, json=saved).get_json() == {"error": 0}
assert fetched == ["http://onlyoffice/cache/files/abc/output.docx?md5=1"]  # fetched over the internal network
row = sqlite3.connect(km.DB_PATH).execute("SELECT version, updated_by FROM documents WHERE id=?", (report,)).fetchone()
assert row == (2, "0521-sam") and c.get(f"/document/{report}/download").data == b"PK-edited"
assert b"Version 1" in c.get(f"/document/{report}/versions").data
post("/who", name="0521-nic")  # no edit rights here: can read and download, not change
assert json.loads(re.search(rb'id="office-config">(.*?)</script>', c.get(f"/document/{report}").data).group(1))["editorConfig"]["mode"] == "view"
assert c.post(f"/folder/{dfid}/documents/doc", data={"blank": "1"}).status_code == 403
assert post(f"/document/{report}/delete").status_code == 403

# VMs: ISO and other VM images, uploaded or copied straight into <files>/<Folder>/VMs; download only
post("/who", name="admin", pin="1234")
assert c.post(f"/folder/{dfid}/documents/vms", data={"file": (io.BytesIO(b"iso"), "kali.iso")}).status_code == 302
assert c.post(f"/folder/{dfid}/documents/vms", data={"blank": "1"}).status_code == 302  # no blank VM
assert c.post(f"/folder/{dfid}/documents/vms", data={"file": (io.BytesIO(b"x"), "switch.vmsd")},
              headers={"X-Requested-With": "fetch"}).json == {"added": 1, "refused": []}  # any file of a VM folder
vm = sqlite3.connect(km.DB_PATH).execute("SELECT id, url FROM documents WHERE kind='vms' ORDER BY id").fetchall()
assert len(vm) == 2 and "/VMs/kali.iso" in vm[0][1], vm
assert c.get(f"/document/{vm[0][0]}").headers["Location"].endswith(f"/document/{vm[0][0]}/download")
vmdir = km.upload_path(vm[0][1]).parent
(vmdir / "win10.ova").write_bytes(b"ova"); (vmdir / "notes.txt").write_text("x")
page = c.get(f"/folder/{dfid}/vms").data.decode()
assert "win10.ova" in page and "kali.iso" in page and "notes.txt" in page  # everything copied in is listed
(vmdir / "win10.ova").unlink()
assert "win10.ova" not in c.get(f"/folder/{dfid}/vms").data.decode()  # and dropped when deleted on PC1
post(f"/document/{vm[0][0]}/delete")
assert not (vmdir / "kali.iso").exists()  # removing a VM image deletes the file
assert c.get(f"/folder/{dfid}/reflections").status_code == 404
# a VM folder: files kept together in VMs/<vm>/, served as one .ova (ovf first, then manifest, then the disks it names)
ovf = b'<Envelope><References><File ovf:href="switch-disk1.vmdk" ovf:id="f1"/></References></Envelope>'
for name, data in (("switch-disk1.vmdk", b"D" * 1000), ("switch.ovf", ovf), ("switch.mf", b"SHA256(switch.ovf)= x")):
    assert c.post(f"/folder/{dfid}/documents/vms", data={"file": (io.BytesIO(data), name), "vm": "Switch"},
                  headers={"X-Requested-With": "fetch"}).json["added"] == 1
assert c.post(f"/folder/{dfid}/documents/vms", data={"file": (io.BytesIO(b"D" * 10), "switch-disk1.vmdk"), "vm": "Switch"},
              headers={"X-Requested-With": "fetch"}).status_code == 200  # re-upload replaces, no "(2)"
assert (vmdir / "Switch" / "switch-disk1.vmdk").read_bytes() == b"D" * 10 and not list((vmdir / "Switch").glob("*(2)*"))
page = c.get(f"/folder/{dfid}/vms").data.decode()
assert page.count(">switch-disk1.vmdk<") == 1 and "Open in VMware" in page and 'id="vm-Switch"' in page
r = c.get(f"/folder/{dfid}/vm/Switch/download")
import tarfile as tf
body = r.get_data()
assert int(r.headers["Content-Length"]) == len(body) and "Switch.ova" in r.headers["Content-Disposition"]
t = tf.open(fileobj=io.BytesIO(body))
assert t.getnames() == ["switch.ovf", "switch.mf", "switch-disk1.vmdk"] and t.extractfile("switch-disk1.vmdk").read() == b"D" * 10
(vmdir / "Router").mkdir(); (vmdir / "Router" / "router.ovf").write_bytes(b"<x/>")
assert "router.ovf" in c.get(f"/folder/{dfid}/vms").data.decode()  # VM folders copied in on PC1 are listed
post(f"/folder/{dfid}/vm-folders", name="Firewall")
assert (vmdir / "Firewall").is_dir() and 'id="vm-Firewall"' in c.get(f"/folder/{dfid}/vms").data.decode()  # empty folder shown
iso = c.post(f"/folder/{dfid}/documents/vms", data={"file": (io.BytesIO(b"fw"), "fw.iso")}, headers={"X-Requested-With": "fetch"})
fw = sqlite3.connect(km.DB_PATH).execute("SELECT id FROM documents WHERE name='fw.iso'").fetchone()[0]
assert c.post(f"/document/{fw}/move", data={"vm": "Firewall"}, headers={"X-Requested-With": "fetch"}).json == {"ok": 1}
assert (vmdir / "Firewall" / "fw.iso").exists() and not (vmdir / "fw.iso").exists()
assert c.get(f"/document/{fw}/download").data == b"fw"
c.post(f"/document/{fw}/move", data={"vm": ""}, headers={"X-Requested-With": "fetch"})
assert (vmdir / "fw.iso").exists() and not (vmdir / "Firewall" / "fw.iso").exists()
# devices can be linked to VM folders by hand: kept per device (sheet/id), follow a folder rename
assert c.post(f"/folder/{dfid}/diagram-links", data={"device": "p1/sw", "vm": "Switch"}).json["links"] == {"p1/sw": "Switch"}
c.post(f"/folder/{dfid}/diagram-links", data={"device": "p1/pc", "vm": ""})  # not linked, even if its name matches
assert km.diagram_links("Docs") == {"p1/sw": "Switch", "p1/pc": ""}
# rename a VM folder and give it a description and logins; the files (and their links) move with it
c.post(f"/folder/{dfid}/vm/Switch/edit", data={"name": "Core switch", "description": "IOS 15.2 core switch",
                                                "user": ["admin", ""], "password": ["cisco123", ""]})
assert not (vmdir / "Switch").exists() and (vmdir / "Core switch" / "switch.ovf").exists()
assert km.diagram_links("Docs")["p1/sw"] == "Core switch"  # the diagram link follows the rename
page = c.get(f"/folder/{dfid}/vms").data.decode()
assert 'id="vm-Core switch"' in page and "IOS 15.2 core switch" in page and 'data-copy="cisco123"' in page and "1 login" in page
sw = sqlite3.connect(km.DB_PATH).execute("SELECT id FROM documents WHERE name='switch.ovf'").fetchone()[0]
assert c.get(f"/document/{sw}/download").status_code == 200 and c.get(f"/folder/{dfid}/vm/Core switch/download").status_code == 200
assert "switch.ovf" in page and ".km-vm.json" not in page  # the notes file isn't listed
c.post(f"/folder/{dfid}/vm/Core switch/edit", data={"name": "Firewall"})  # taken: refused
real_rename = km.os.rename
def busy(*a):
    raise PermissionError(13, "Permission denied")
km.os.rename = busy  # Windows refusing the rename (a file in the folder is open): a message, not a server error
r = c.post(f"/folder/{dfid}/vm/Core switch/edit", data={"name": "Core 2", "description": "kept"}, follow_redirects=True)
km.os.rename = real_rename
assert r.status_code == 200 and "in use" in r.data.decode() and (vmdir / "Core switch").exists()
assert km.vm_notes(vmdir / "Core switch")["description"] == "kept"
assert (vmdir / "Core switch").exists()
c.post(f"/folder/{dfid}/vm/Core switch/edit", data={"name": "Switch", "description": "", "user": [], "password": [],
                                                    "tags": "Core, cisco, Cisco"})
post(f"/folder/{dfid}/vm/Switch/type", type="switch")  # picked by clicking the folder's icon
post(f"/folder/{dfid}/vm/Switch/edit", name="Switch", tags="Core, cisco, Cisco")  # editing keeps the type
assert {k: km.vm_notes(vmdir / "Switch")[k] for k in ("type", "tags")} == {"type": "switch", "tags": ["Core", "cisco"]}
page = c.get(f"/folder/{dfid}/vms").data.decode()
assert "cisco-icons/switch.png" in page and 'class="tag"' in page
assert 'id="vm-Switch"' in c.get(f"/folder/{dfid}/vms?tag=CISCO").data.decode()
assert 'id="vm-Switch"' not in c.get(f"/folder/{dfid}/vms?tag=edge").data.decode()
# a folder's icon (a draw.io symbol) and tags show on Home, in the tree and in its header; Home filters by tag
post(f"/folder/{dfid}/meta", icon="rocket")
post(f"/folder/{dfid}/meta", tags="Lab, lab ,  Cisco gear")  # each form sends only its own field
home = c.get("/").data.decode()
assert "M14.5 4.5c2.5-1 5-1 5-1" in home and "Cisco gear" in home and "Docs" in c.get("/?tag=lab").data.decode()
assert "No folder is tagged nothing" in c.get("/?tag=nothing").data.decode()
post(f"/folder/{dfid}/meta", icon="router", tags="")  # a device symbol is not a folder icon
post(f"/folder/{dfid}/cover", preset="dusk")
assert "/static/covers/dusk.svg" in c.get("/").data.decode() and c.get("/static/covers/dusk.svg").status_code == 200
post(f"/folder/{dfid}/cover", preset="../app")  # not a preset: nothing changes
assert sqlite3.connect(km.DB_PATH).execute("SELECT cover FROM folders WHERE id=?", (dfid,)).fetchone()[0] == "/static/covers/dusk.svg"
post(f"/folder/{dfid}/cover", remove="1")
assert sqlite3.connect(km.DB_PATH).execute("SELECT icon, tags FROM folders WHERE id=?", (dfid,)).fetchone() == (None, "")
# the page sends each file as the raw body (?name=&vm=): saved straight into place, under a hidden name until whole
r = c.post(f"/folder/{dfid}/documents/vms?name=disk%201.vmdk&vm=Raw", data=b"R" * 5000,
           headers={"X-Requested-With": "fetch", "Content-Type": "application/octet-stream"})
assert r.json == {"added": 1, "refused": []} and (vmdir / "Raw" / "disk 1.vmdk").read_bytes() == b"R" * 5000
assert not list((vmdir / "Raw").glob(".part-*"))
r = c.post(f"/folder/{dfid}/resources?name=notes.pdf", data=b"%PDF", headers={"X-Requested-With": "fetch", "Content-Type": "application/octet-stream"})
assert r.status_code == 200 and "notes.pdf" in c.get(f"/folder/{dfid}").data.decode()
post(f"/folder/{dfid}/vm/Raw/delete")
# the overview shows the network diagram in draw.io's viewer once there is one (the VMs page doesn't); its XML comes
# from the .drawio file, or from inside the PNG for diagrams saved before sheets existed
assert c.get(f"/folder/{dfid}/diagram.drawio").status_code == 404 and b"data-vmdiagram" not in c.get(f"/folder/{dfid}").data
lab = '<mxfile><diagram name="Lab"><mxGraphModel><root><mxCell id="0"/></root></mxGraphModel></diagram></mxfile>'
src = km.store("lab.drawio", lambda p: p.write_text(lab), "Docs", "Overview")
post(f"/folder/{dfid}/section/diagram", html=f'<div class="drawio-sheets" data-source="{src}"><figure data-sheet="Lab"><img data-drawio="1" src="/uploads/x.png" alt="Lab"></figure></div>')
assert c.get(f"/folder/{dfid}/diagram.drawio").data.decode() == lab
ov = c.get(f"/folder/{dfid}").data.decode()
assert "data-vmdiagram" in ov and "drawio-viewer" in ov and "data-vmdiagram" not in c.get(f"/folder/{dfid}/vms").data.decode()
assert '"Switch"' in ov.split("data-vms=")[1][:80] and "data-linkmode" in ov and "data-editdiagram" in ov and 'class="diagram-pictures" hidden' in ov
import struct, zlib as zl
chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zl.crc32(kind + body))
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"\0" * 13) + chunk(b"tEXt", b"mxfile\0" + urllib.parse.quote(lab).encode()) + chunk(b"IEND", b"")
assert km.drawio_xml_from_png(png) == lab and km.drawio_xml_from_png(b"not a png") is None
assert '"p1/sw": "Switch"' in ov and f'data-vmurl="/folder/{dfid}/vms"' in ov
assert km.diagram_links("Docs") == {"p1/sw": "Switch", "p1/pc": ""}  # renamed to Core switch and back further up
post(f"/folder/{dfid}/section/diagram", html="")
# Resources take folders too: a dropped or picked folder keeps its structure and is listed as one folder
for path, data in (("Tools", b"a"), ("Tools/scripts", b"bb")):
    r = c.post(f"/folder/{dfid}/resources?name=x.txt&vm=Tools&dir={path}", data=data,
               headers={"X-Requested-With": "fetch", "Content-Type": "application/octet-stream"})
    assert r.status_code == 200
res = km.UPLOADS / "Docs" / "Resources"
assert (res / "Tools" / "x.txt").read_bytes() == b"a" and (res / "Tools" / "scripts" / "x.txt").read_bytes() == b"bb"
page = c.get(f"/folder/{dfid}").data.decode()
assert 'class="resfolder"' in page and "2 files" in page and "scripts/x.txt" in page and "webkitdirectory" in page
r = c.get(f"/folder/{dfid}/resources/folder/Tools.zip")  # the whole folder, subfolders kept
import zipfile as zf
z = zf.ZipFile(io.BytesIO(r.get_data()))
assert "Tools.zip" in r.headers["Content-Disposition"] and z.testzip() is None
assert sorted(z.namelist()) == ["Tools/scripts/x.txt", "Tools/x.txt"] and z.read("Tools/scripts/x.txt") == b"bb"
assert c.get(f"/folder/{dfid}/resources/folder/Nope.zip").status_code == 404
post(f"/folder/{dfid}/resources/folder/Tools/delete")
assert 'class="resfolder"' not in c.get(f"/folder/{dfid}").data.decode() and "notes.pdf" in c.get(f"/folder/{dfid}").data.decode()
# a VMware folder (.vmx): the whole folder as <vm>.tar, network settings and all; nothing to download in an empty one
(vmdir / "Win10").mkdir()
for n, data in (("Win10.vmx", b'ethernet0.connectionType = "custom"'), ("Win10.vmdk", b"V" * 700), ("Win10.nvram", b"N")):
    (vmdir / "Win10" / n).write_bytes(data)
(vmdir / "Win10" / ".km-vm.json").write_text("{}")
r = c.get(f"/folder/{dfid}/vm/Win10/download")
body = r.get_data()
assert int(r.headers["Content-Length"]) == len(body) and "Win10.tar" in r.headers["Content-Disposition"]
t = tf.open(fileobj=io.BytesIO(body))
assert sorted(t.getnames()) == ["Win10/Win10.nvram", "Win10/Win10.vmdk", "Win10/Win10.vmx"]
assert t.extractfile("Win10/Win10.vmx").read().startswith(b"ethernet0")
assert "Download VM" in c.get(f"/folder/{dfid}/vms").data.decode()
assert c.get(f"/folder/{dfid}/vm/Firewall/download").status_code == 404
# disks of 8 GB and more fit (GNU size field), and Content-Length still matches the headers
big = tf.TarInfo("x/" + "d" * 120 + ".vmdk"); big.size = 9 * 1024 ** 3
assert len(big.tobuf(tf.GNU_FORMAT)) % 512 == 0
post(f"/folder/{dfid}/vm/Switch/delete")
assert not (vmdir / "Switch").exists() and "switch.ovf" not in c.get(f"/folder/{dfid}/vms").data.decode()

assert post(f"/folder/{dfid}/delete").status_code == 302  # a folder with documents and reflections can be deleted

# AAR: title + points (observation / reflection / recommendation); anyone adds, only admins correct,
# nobody deletes (enforced by the database)
post("/who", name="0521-nic")
assert post("/aar/new", title="Empty", observation=[""], reflection=[""], recommendation=[""]).status_code == 200  # rejected
post("/aar/new", title="Exercise 1", observation=["Comms slow", "Kit late"], reflection=["One radio", ""],
     recommendation=["Issue two radios", "Book kit earlier"])
import json
assert [p["observation"] for p in json.loads(sqlite3.connect(km.DB_PATH).execute("SELECT body FROM aar_entries").fetchone()[0])] == ["Comms slow", "Kit late"]
assert b"Issue two radios" in c.get("/aar/1").data and b"Book kit earlier" in c.get("/aar").data
# no title needed: the entry is named by its date
r = post("/aar/new", observation=["Lab PCs too slow"], reflection=["Old hardware"], recommendation=["Upgrade RAM"])
untitled = sqlite3.connect(km.DB_PATH).execute("SELECT id, title FROM aar_entries ORDER BY id DESC").fetchone()
assert r.status_code == 302 and untitled[1] == "" and b"AAR of " in c.get(f"/aar/{untitled[0]}").data
assert b'name="title"' not in c.get("/aar/new").data
# one AAR for everyone: each person's points are added to the end of the same numbered table
post("/who", name="0521-sam")
post("/aar/new", observation=["Sam's point"], reflection=["r"], recommendation=["rec"])
post("/who", name="0521-nic")
page = c.get("/aar").data.decode()
assert page.index("Lab PCs too slow") < page.index("Sam&#39;s point")  # earlier points stay, later ones follow
nums = re.findall(r'id="point-(\d+)"', page)
assert nums == [str(i) for i in range(1, len(nums) + 1)] and len(nums) >= 3  # numbered straight through
assert "0521-sam" in page and "0521-nic" in page
assert post("/aar/1", title="hacked", observation=["x"]).status_code == 403
assert c.get("/aar/1/edit").status_code == 403
post("/who", name="admin", pin="1234")
assert b"Comms slow" in c.get("/aar/1/edit").data
post("/aar/1", title="Exercise 1", observation=["Comms very slow"], reflection=["One radio"], recommendation=["Issue two radios"])
db = sqlite3.connect(km.DB_PATH)
assert "Kit late" in db.execute("SELECT body FROM aar_history").fetchone()[0]  # original kept
assert b"Earlier wording" in c.get("/aar/1").data
for sql in ["DELETE FROM aar_entries", "DELETE FROM aar_history", "UPDATE aar_history SET body='x'",
            "UPDATE aar_entries SET author='someone'"]:
    try:
        db.execute(sql); raise AssertionError(sql + " should have been blocked")
    except sqlite3.IntegrityError:
        pass
db.rollback()

# Google Drive import: a fake download laid out like the real "Smelling Time" folder
import zipfile, importer
PNS = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
cell = lambda t: f"<a:tc><a:txBody><a:p><a:r><a:t>{t}</a:t></a:r></a:p></a:txBody></a:tc>"
row = lambda *ts: "<a:tr>" + "".join(cell(t) for t in ts) + "</a:tr>"
drive = tempfile.mkdtemp()
top = os.path.join(drive, "Smelling Time")
files = {"NV Slides 3.0 Final Final.pptx": None, "network.drawio": "<mxfile/>", "network v2.drawio": "<mxfile/>",
         "presentation changes.txt": "flow", "RivalBlocks NV.pptx": "x", "NV Documentation (Ours).docx": "x",
         "NV Documentation Artefacts (Other Group)/Emails/ASD/content.txt": "Q3 close",
         "NV Documentation Artefacts (Other Group)/Audio/call.wav": "RIFF",
         "NV Documentation (Other Group)/NV Documentation (Other Group).docx": "x",
         "Archive/packetcapture-em1.pcap": "pcap", "Archive/Feedback.txt": "old"}
for name, data in files.items():
    os.makedirs(os.path.dirname(os.path.join(top, name)), exist_ok=True)
    if data is not None:
        with open(os.path.join(top, name), "w") as f:
            f.write(data)
with zipfile.ZipFile(os.path.join(top, "NV Slides 3.0 Final Final.pptx"), "w") as z:
    z.writestr("ppt/presentation.xml", f'<p:presentation {PNS}><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>')
    z.writestr("ppt/_rels/presentation.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                                  '<Relationship Id="rId1" Target="slides/slide1.xml"/></Relationships>')
    z.writestr("ppt/slides/slide1.xml", f"""<p:sld {PNS}><p:cSld><p:spTree><p:graphicFrame><a:graphic><a:graphicData><a:tbl>
        {row("S/N", "Observation", "Reflection", "Recommendation")}{row("1", "Not enough workstations", "More trainees than PCs", "One each")}
        </a:tbl></a:graphicData></a:graphic></p:graphicFrame></p:spTree></p:cSld></p:sld>""")
shutil.make_archive(os.path.join(drive, "download"), "zip", drive, "Smelling Time")
shutil.rmtree(top)  # leave only the zip, as Drive gives it

importer.main([drive, "--dry-run"])
db = sqlite3.connect(km.DB_PATH)
assert not db.execute("SELECT 1 FROM folders WHERE name='RivalBlocks'").fetchone()  # dry run changed nothing
importer.main([drive])
resources_of = lambda f: " | ".join(r[0] for r in db.execute(
    "SELECT r.title || ' ' || r.url FROM resources r JOIN folders f ON f.id=r.folder_id WHERE f.name=?", (f,)))
rival, tik = resources_of("RivalBlocks"), resources_of("TikTubeYouTok")
docs_in = lambda f: {r[0] for r in db.execute("SELECT d.kind || ':' || d.name FROM documents d JOIN folders f ON f.id=d.folder_id WHERE f.name=?", (f,))}
assert "slides:RivalBlocks NV.pptx" in docs_in("RivalBlocks") and "slides:RivalBlocks NV.pptx" not in docs_in("TikTubeYouTok")
assert "doc:NV Documentation (Ours).docx" in docs_in("TikTubeYouTok") and "slides:NV Slides 3.0 Final Final.pptx" in docs_in("RivalBlocks")
assert "(Ours)" not in rival
assert "network.drawio " in tik and "network.drawio " not in rival and "network v2.drawio" in rival and "network v2.drawio" in tik
assert "packetcapture-em1.pcap" in tik and "Feedback" not in tik + rival  # only the pcap comes from Archive
assert "doc:NV Documentation (Other Group).docx" in docs_in("RivalBlocks") and "Emails" in rival
deck_urls = {r[0] for r in db.execute("SELECT url FROM documents WHERE name='NV Slides 3.0 Final Final.pptx'")}
assert len(deck_urls) == 1  # in both folders' Slides, stored once
pcap = db.execute("SELECT url FROM resources WHERE title='packetcapture-em1.pcap'").fetchone()[0]
assert km.upload_path(pcap) == km.UPLOADS / "TikTubeYouTok" / "Resources" / "packetcapture-em1.pcap"  # stored logically
assert km.upload_path(db.execute("SELECT url FROM documents WHERE name='RivalBlocks NV.pptx'").fetchone()[0]) == \
    km.UPLOADS / "RivalBlocks" / "Slides" / "RivalBlocks NV.pptx"
emails = db.execute("SELECT html FROM pages WHERE title='Emails'").fetchone()[0]
assert "<h2>ASD</h2>" in emails and "Q3 close" in emails
assert "<audio" in db.execute("SELECT html FROM pages WHERE title='Audio'").fetchone()[0]
assert json.loads(db.execute("SELECT body FROM aar_entries WHERE title='AAR from NV Slides 3.0 Final Final'").fetchone()[0]) == [
    {"observation": "Not enough workstations", "reflection": "More trainees than PCs", "recommendation": "One each"}]
counts = lambda: [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("folders", "pages", "aar_entries")]
before = counts(); importer.main([drive]); assert counts() == before  # running again adds nothing
assert c.get("/folder/%d" % db.execute("SELECT id FROM folders WHERE name='RivalBlocks'").fetchone()[0]).status_code == 200

# accounts made before groups (group+name, e.g. "0611lee") are renamed to group-name, with their work
db = sqlite3.connect(km.DB_PATH)
db.execute("INSERT INTO users(name, display_name, batch_id) VALUES ('0611lee', 'Lee', '0611')")
db.execute("INSERT INTO perms(folder_id, subject) VALUES (1, '0611lee')")
db.execute("UPDATE pages SET updated_by='0611lee' WHERE id=1")
db.commit()
with km.connect() as conn:
    km.rename_old_usernames(conn)
assert db.execute("SELECT 1 FROM users WHERE name='0611-lee'").fetchone() and not db.execute("SELECT 1 FROM users WHERE name='0611lee'").fetchone()
assert db.execute("SELECT subject FROM perms WHERE subject LIKE '0611%'").fetchone()[0] == "0611-lee"
assert db.execute("SELECT updated_by FROM pages WHERE id=1").fetchone()[0] == "0611-lee"

# sign-in: trainees pick a name (no PIN field for them); admins sign in with a PIN
page = c.get("/who").data.decode()
assert 'value="0521-nic"' in page and "Admin sign-in" in page and page.count('name="pin"') == 1
# admin: remove a person, remove a group, add/change/remove admins
post("/who", name="admin", pin="1234")
assert ">Alpha<" in c.get("/admin").data.decode()
post("/admin/batch", batch="Gone", names="Ann, Bo")
post("/admin/perm", folder_id="1", subject="batch:gone"); post("/admin/perm", folder_id="1", subject="gone-bo")
post("/admin/user/gone-ann/delete")
assert not db.execute("SELECT 1 FROM users WHERE name='gone-ann'").fetchone()
post("/admin/group/gone/delete")
assert not db.execute("SELECT 1 FROM users WHERE batch_id='gone'").fetchone() and not db.execute("SELECT 1 FROM batches WHERE id='gone'").fetchone()
assert not db.execute("SELECT 1 FROM perms WHERE subject IN ('batch:gone', 'gone-bo')").fetchone()
post("/admin/user/admin/delete")  # admins aren't removed as trainees
assert db.execute("SELECT 1 FROM users WHERE name='admin'").fetchone()
post("/admin/admins", name="Kim", pin="5555")
post("/admin/admins", name="0521-nic", pin="5555")  # a taken name doesn't turn a trainee into an admin
assert db.execute("SELECT is_admin FROM users WHERE name='0521-nic'").fetchone()[0] == 0
post("/admin/admins/kim/pin", pin="9999")
assert post("/who", name="kim", pin="9999").status_code == 302
post("/admin/admins/kim/delete")  # can't remove yourself
assert db.execute("SELECT 1 FROM users WHERE name='kim'").fetchone()
post("/who", name="admin", pin="1234"); post("/admin/admins/kim/delete")
assert not db.execute("SELECT 1 FROM users WHERE name='kim'").fetchone()

# backup copies db + uploads
dest = tempfile.mkdtemp(); km.backup(dest)
assert any(f.endswith(".db") for f in os.listdir(dest)) and os.path.isdir(os.path.join(dest, "uploads"))
print("all checks passed")
