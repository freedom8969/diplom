import sys
sys.path.insert(0, sys.path[0])
from docx import Document
import builder
from content_front import front, INTRO
from content_ch1 import CH1
from content_ch2 import CH2
from content_ch3 import CH3
from content_end import CONCL, REFS, appendices

out = sys.argv[1]
doc = Document()
builder.setup(doc)
front(doc)
builder.render(doc, INTRO + CH1 + CH2 + CH3 + CONCL + REFS + appendices(), sys.path[0] + "/fig")
doc.save(out)
print("saved", out)
