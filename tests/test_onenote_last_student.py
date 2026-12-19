"""Synthetic check: the last student's closed group is followed by page-list entries, which must not be read as open sections."""
import os,sys,tempfile
from unittest.mock import patch
from urllib.parse import quote
from _common import APPDIR,guard
os.environ['HOME']=tempfile.mkdtemp(prefix='sf-last-student-');guard(os.environ['HOME']);sys.path.insert(0,APPDIR)
import onenote_class as C
BASE='https://example.sharepoint.com/Doc.aspx?sourcedoc={test}'
PAGES=['Untitled Page, page 1 of 2, Page. Select to open page contents.','Task 3, page 2 of 2, Page. Selected.']
def resolved(name):return BASE+'&wd=target('+quote(name+'/Homework.one|s1/Task 3|p1/',safe='')+')'
class Tree:
    def __init__(self,page,open_group):
        self.page=page;self.clicks=[]
        self.groups=['Alex Example, Section Group. Select to expand and display inner sections.',
                     'Zoe  Last, Section Group. Select to expand and display inner sections.']   # double space, as OneNote shows some names
        self.open=open_group
    @property
    def labels(self):
        out=[self.groups[0]]+[self.groups[1]]
        if self.open:out+=['Handouts, Section. Select to open section.','Homework, Section. Select to open section.']
        return out+PAGES
    def get_by_role(self,*a,**kw):return self
    def count(self):return len(self.labels)
    def locator(self,*a):return self
    def evaluate(self,*a):return self.labels
    def nth(self,index):self.index=index;return self
    def click(self):
        label=self.labels[self.index];self.clicks.append(label)
        if label.startswith('Zoe'):self.open=not self.open
        elif label.startswith('Homework'):self.page.url=resolved('Zoe  Last')
class Notebook:
    def __init__(self,open_group):self.url=BASE;self.tree=Tree(self,open_group)
    def goto(self,url,**kw):self.url=url
    def wait_for_timeout(self,ms):pass
for open_group in (False,True):
    p=Notebook(open_group)
    with patch.object(C,'_frame',lambda _:p.tree),patch.object(C,'same_notebook',lambda *a:True):
        got=C.open_section(p,BASE,'Zoe Last','Homework',lambda *_:None)
    assert got is p.tree,(open_group,got,p.tree.clicks)
    group_clicks=[c for c in p.tree.clicks if c.startswith('Zoe')]
    assert len(group_clicks)==(0 if open_group else 1),p.tree.clicks      # a closed group is opened once; an open one is left open
    assert p.tree.clicks[-1].startswith('Homework')
print('PASS the last student\'s closed group is opened even though page entries follow it, and an open one is not shut')
