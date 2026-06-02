path = r'd:\畢業專題實作\geo-orchestrator\analysis\eo_tools.py'

with open(path, 'r', encoding='utf-8') as f:
    content = f.read()

old = 'format="GTiff"'
new = 'format="GeoTIFF"'
fixed = content.replace(old, new)
count = content.count(old)

with open(path, 'w', encoding='utf-8') as f:
    f.write(fixed)

print(f"已替換 {count} 處 GTiff → GeoTIFF")
print(f"剩餘 GTiff: {fixed.count(old)}")
print(f"目前 GeoTIFF: {fixed.count(new)}")
