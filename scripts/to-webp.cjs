// 把 public/images 下的 jpg 批量转成 webp（一次性工具脚本，不参与站点构建）
// 依赖：先在本地执行 `npm i -D sharp`，再运行 `node scripts/to-webp.cjs`
const sharp = require('sharp');
const fs = require('fs');
const path = require('path');

const DIR = path.join(__dirname, '..', 'public', 'images');
const files = fs.readdirSync(DIR).filter(f => /\.(jpe?g)$/i.test(f));

(async () => {
  let before = 0, after = 0, n = 0;
  for (const f of files) {
    const src = path.join(DIR, f);
    const out = path.join(DIR, f.replace(/\.jpe?g$/i, '.webp'));
    const s1 = fs.statSync(src).size;
    await sharp(src).rotate().webp({ quality: 72, effort: 5 }).toFile(out);
    const s2 = fs.statSync(out).size;
    before += s1; after += s2; n++;
    console.log(`${f}: ${(s1 / 1024).toFixed(0)}KB -> ${(s2 / 1024).toFixed(0)}KB`);
  }
  console.log(`\n共 ${n} 张: ${(before / 1048576).toFixed(1)}MB -> ${(after / 1048576).toFixed(1)}MB  节省 ${(100 - after / before * 100).toFixed(0)}%`);
})();
