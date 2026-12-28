"""Check the workbook's DISPIMG bindings independently of each candidate."""
import re
import xml.etree.ElementTree as et
import zipfile


def products(workbook):
    with zipfile.ZipFile(workbook) as z:
        strings = ["".join(x.itertext()).strip() for x in et.fromstring(z.read("xl/sharedStrings.xml"))]
        rels = {x.get("Id"): x.get("Target") for x in et.fromstring(z.read("xl/_rels/cellimages.xml.rels"))}
        pics = {}
        for pic in et.fromstring(z.read("xl/cellimages.xml")).findall(".//{*}pic"):
            prop = pic.find(".//{*}cNvPr")
            blip = pic.find(".//{*}blip")
            rid = next(v for k, v in blip.attrib.items() if k.endswith("}embed"))
            pics[prop.get("name")] = [rels[rid], prop.get("descr", "")]
        result = []
        for row in et.fromstring(z.read("xl/worksheets/sheet1.xml")).findall(".//{*}row"):
            cells = {}
            for col in row:
                v = col.findtext("{*}v") or ""
                cells[re.sub(r"\d", "", col.get("r"))] = strings[int(v)] if col.get("t") == "s" else v
            key = re.search(r"ID_[0-9A-F]+", cells.get("C", ""))
            if key and key[0] in pics:
                image, description = pics[key[0]]
                result.append(dict(row=row.get("r"), model=cells["D"], dimensions=cells["G"],
                                   installation=cells["I"], image=image, description=description))
        if len(result) != 9:
            raise ValueError("expected nine product image links")
        return result
