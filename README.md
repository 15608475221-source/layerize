# layerize — 图片自动分层 → 分层 PSD

## Pro 六层语义分层(`python -m layerize.pro`)

把海报拆成 **6 个语义图层**(Logo / 主文字 / 辅助文字 / 装饰 / 核心主体 / 背景),
混合引擎,4 步流程,终检自动重跑,输出 PSD + 各层 PNG + 报告。

```powershell
python -m layerize.pro "海报.png"            # 默认输出到 桌面/<名>_pro
python -m layerize.pro "海报.png" --out "D:\out" --rerun 2 --no-logo
```

**混合引擎分工**(每张图仅 ~2 次 API:Logo + 背景,其余本地):
- 主/辅文字 → OCR(rapidocr,按字号高度分主/辅),笔画级
- 核心主体 → rembg(`--subject-engine gemini` 可改用 Gemini)
- 装饰 → 显著性启发式(排除已识别元素)
- Logo → gemini-3-pro-image(绿幕色键;`--no-logo` 关闭)
- 背景 → 各前景并集的补集 + gpt-image-2 填洞

**质量红线的真实达成度**:
- ✅ #3 像素零偏移 / #4 零遗漏:**架构保证** —— 前景层全用原图像素、背景为精确补集,
  重组与原图逐像素一致(实测还原差值 ~0.005)。
- ⚙ #2 补全无违和:gpt-image-2 填背景洞,仅改洞区,洞外严格保原图。
- ⚠ #1 零误分类:**尽力**。OCR 未检出的文字(如部分韩文)会漏进主体/装饰;装饰为启发式。
  靠 `_report.txt` + 各层 PNG 核查,据需调 `--maintext-min-frac` 或换 `--subject-engine`。

输出目录含:`<名>_layered.psd`、`layers/*.png`(6 层)、`_recomposite_preview.png`、`_report.txt`。

---



输入一张 PNG/JPG(如海报),自动拆分为 **文字 / 主体 / 装饰 / 背景** 四类图层,
对抠走前景后留下的空洞用 **gpt-image-2**(或 OpenCV)做内容感知补全/背景重建,
导出一个保留原始尺寸、图层已命名、可在 Photoshop / Photopea 里移动编辑的 **分层 PSD**(默认存到桌面)。

## 技术栈
- **pytoshop** — 写分层 PSD
- **rembg**(onnxruntime)— 主体抠图
- **rapidocr-onnxruntime** — 文字检测(无需 torch/paddle)
- **opencv-python** — 蒙版细化、显著性、cv2.inpaint 兜底
- **openai** — gpt-image-2 `images.edit` 背景重建

## 安装
```powershell
cd C:\Users\dengqile\layerize
pip install -r requirements.txt
```
首次运行会自动下载 rembg(~170MB)与 rapidocr 模型,之后离线可用。

## 配置网关
复制 `.env.example` 为 `.env` 并填入 `OPENAI_API_KEY` 与 `OPENAI_BASE_URL`,
或设为系统环境变量。也可用 `--api-key` / `--base-url` 在命令行覆盖。

## 用法
```powershell
# 默认 gpt 引擎重建背景,PSD 导出到桌面
python -m layerize.cli "D:\path\to\poster.jpg"

# 先不打网关,用 OpenCV 修复跑通流程
python -m layerize.cli "poster.jpg" --inpaint-engine cv2

# 常用开关
python -m layerize.cli "poster.jpg" `
  --out "D:\out\" `            # 指定输出目录或文件
  --inpaint-engine gpt `       # gpt | cv2 | none
  --lang ch `                  # OCR 语言
  --no-decoration `            # 跳过装饰层
  --text-box                   # 文字用整框而非笔画精抠
```

## 抠图引擎(主体层)

- `--subject-engine rembg`(默认):本地、忠实(原图逐像素),适合精确分层。
- `--subject-engine gemini`:用 `gemini-3-pro-image`(Gemini `generateContent` 协议)。
  做法是让模型把背景换成纯绿,再色键转真 alpha。**两点注意**:
  1. 务必用 `--subject-desc` 精确描述要抠的主体,否则密集海报会被整张保留:
     ```powershell
     python -m layerize.cli "poster.png" --subject-engine gemini `
       --subject-desc "ONLY the central basketball player character; exclude text, logos, panels"
     ```
  2. Gemini 是**重绘式**抠图,主体非原图逐像素(会被重新生成),适合要"干净好看"而非"精确还原"的场景。

## 网关(网易雷火,已配置在 .env)

- OpenAI 兼容(gpt-image-2 背景重建):base `https://ai.leihuo.netease.com/v1`,
  端点 `/images/edits`(复数;内部文档写的单数 `/images/edit` 是错的),**不要传 `response_format`**。
- Gemini(gemini-3-pro-image):同主机 `…/v1beta/models/<model>:generateContent`,
  Bearer 鉴权,请求/响应走 Google `contents/parts/inline_data` 格式。

## 输出图层(自下而上)
1. `背景 Background` — 已重建,不透明
2. `装饰 Decorations` — 启发式(显著性 − 主体 − 文字)
3. `主体 Subject` — rembg 抠图
4. `文字 Text` — OCR 检测 + 笔画精抠
5. `原图参考 Original` — 置顶,默认隐藏,用于对照

## 说明与限制
- **装饰层为启发式结果**:基于频谱残差显著性,非真正的实例分割。
  需要更精确可后续接入 SAM(计划中的 `--sam`,需 torch + 检查点)。
- gpt 引擎只把生成像素合成回空洞,其余像素严格保留原图,因此 API 改变整图
  分辨率/细节不影响已知背景;若网关失败会自动回退 `cv2.inpaint`。
- 文字与主体重叠时,**文字优先级更高**。
