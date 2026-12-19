# 翻译服务问题

关于 API 配置、Token 消耗、服务选择等问题。

---

## 没配置 API，可以用吗？

### 问题描述

我没有配置 API Key，可以直接使用翻译功能吗？

### 原因

大多数翻译服务需要 API Key 才能使用，但项目提供了免费的翻译服务选项。

### 解决方案

**可以使用，但有限制：**

使用 `pdf2zh_next` 引擎时，可选择 **Hybrid Free** 或 **哔哩哔哩**。SiliconFlow Free 也是免 Key 服务，近期有用户反馈限流。

::: warning 注意
免费服务可能存在以下限制：
- 可能会漏翻译一些内容
- 翻译质量可能不如付费服务
- 有并发数限制
:::

**建议配置自己的 API：**
为了获得更好的翻译体验和稳定性，建议您优先自己配置 API Key。

可用的免费试译与推荐服务：
- **首次免费试译**：`pdf2zh_next` + **Hybrid Free**（免 Key，优先哔哩哔哩、失败 Bing 补译，但存在限流与漏译风险）
- **低门槛免费 API 起步**：智谱 `glm-4.7-flash`（需自行申请 Key）
- **日常强烈推荐（付费 API）**：[DeepSeek 官方 / 硅基流动 / 阿里云百炼 / OpenAI 兼容接口](/zh/guide/configuration.md#配置自己的付费-api强烈推荐)（成本极低，稳定且不易漏译）
- [zhipu](/zh/guide/configuration.md#llm-api-配置) - 智谱部分模型免费调用

---

## Token 消耗过多

### 问题描述

感觉翻译消耗的 Token 很多，担心费用问题。

### 原因

1. PDF 页数较多
2. 开启了"提取术语表"功能
3. 重复翻译相同内容（虽然有缓存机制）

### 解决方案

### 了解正常消耗量

请在服务商后台核对本次任务的实际用量。字数、术语提取、重试次数和缓存命中情况都会影响 Token 消耗。

### 减少消耗的方法

1. **关闭提取术语表**
   - 如果您正在使用 pdf2zh_next 引擎
   - 在 Zotero 插件配置中，关闭「提取术语表」选项
   - 这个选项会消耗较多 Token

2. **利用缓存机制**
   - 翻译引擎具有缓存设置
   - 重复对同一篇文献进行翻译时，可能不会消耗过多的 Token（不能保证完全不消耗）

3. **选择更经济的服务**
   - [deepseek](/zh/guide/configuration.md#deepseek) - 有缓存命中机制，性价比高
   - [openailiked](/zh/guide/configuration.md#llm-api-配置) - 火山引擎协作计划，赠送规则以活动页面为准

---

## 如何选择翻译服务？

### 问题描述

翻译服务太多，不知道该选择哪个。

### 原因

不同服务有不同的特点、价格和质量。

### 解决方案

### 免费服务（适合尝试）

| 服务 | 优点 | 缺点 |
|------|------|------|
| **Hybrid Free** | 免费免 Key，适合首次试译 | 易限流、可能出现部分段落漏译 |
| **Bilibili / Bing** | 免费免 Key | 有并发上限，易限流不稳定 |
| **SiliconFlow Free / Google** | 免费免 Key | 近期限流与连接异常较多，**暂不推荐** |

### 免费额度/优惠服务（适合轻度使用）

| 服务 | 优点 | 缺点 |
|------|------|------|
| **openailiked** | 可接入火山引擎，额度和限流以实际模型及账号为准 | 需要注册火山引擎 |
| **silicon** | 邀请奖励以服务商活动为准 | 免费版线程数较低 |
| **zhipu** | 部分模型免费调用 | 免费服务并发数限制 |

### 高质量服务（推荐）

| 服务 | 优点 | 缺点 |
|------|------|------|
| **deepseek（推荐）** | 翻译效果好，有缓存机制 | 需要付费 |
| **aliyunDashScope** | 翻译效果好，新用户有赠送 | 需要付费 |

### 选择建议

- **初次尝试**　可选 Hybrid Free
- **轻度使用**：使用 openailiked（火山引擎）或 zhipu
- **长期使用**：使用 deepseek，性价比最高

---

## QPS 和 Pool Size 如何设置？

### 问题描述

不知道 QPS 和 Pool Size 该设置多少。

### 原因

不同的服务提供商有不同的限制规则。

### 解决方案

QPS 控制每秒发送的请求数。若服务商给出 RPM（每分钟请求数），可用 RPM ÷ 60 估算平均速率。例如额度为 60 RPM 时，可从 1 QPS 开始。遇到限流时，按服务商提示等待，再降低速率复测。

使用 `pdf2zh_next` 时，Pool Size 通常保留默认值 0，让引擎管理并发。服务商另有限制同时进行的请求数时，再按该限制设置 Worker 上限。具体设置见[配置说明](../configuration.md#qps-与-pool-size)。

---

## API Key 配置后仍然报错

### 问题描述

已经配置了 API Key，但翻译时仍然报错提示没有 API Key。

### 原因

1. 配置没有保存或激活
2. 配置的服务名称与选择的不一致
3. API Key 或 URL 配置错误

### 解决方案

1. **检查配置是否激活**
   - 在 LLM API 配置管理中，确保配置已激活（点击"激活"按钮）

2. **检查服务是否已选择**
   - 配置 LLM API 后，还需要在"翻译服务"处选择您需要使用的服务

3. **检查 API Key 和 URL**
   - 确认 API Key 没有多余的空格
   - 确认 URL 格式正确（某些服务不需要配置 URL）
   - openailiked 服务的 URL 示例：
     - 火山引擎：`https://ark.cn-beijing.volces.com/api/v3`
     - SiliconFlow：`https://api.siliconflow.cn/v1`（注意不要有 completions 等后缀）

4. **查看终端日志**
   - 查看终端中的具体错误信息
   - 例如：`DeepSeek API Key is Required` 说明没有配置 DeepSeek API Key

---

## OpenAI 兼容服务如何配置？

### 问题描述

想使用 OpenAI 兼容的第三方服务，不知道如何配置。

### 原因

openailiked 服务选项可以填写所有兼容 OpenAI 格式的 LLM 服务。

### 解决方案

### 配置步骤

1. 在 LLM API 配置管理中选择服务类型为 **openailiked**
2. 填写以下信息：
   - **URL**：您的 LLM 服务供应商提供的 API 地址
   - **API Key**：您的 API 密钥
   - **Model**：模型名称

### 常见 OpenAI 兼容服务示例

| 服务 | URL |
|------|-----|
| 火山引擎 | `https://ark.cn-beijing.volces.com/api/v3` |
| SiliconFlow | `https://api.siliconflow.cn/v1` |
| DeepSeek | `https://api.deepseek.com/v1` |
| 智谱 AI | `https://open.bigmodel.cn/api/paas/v4` |

::: tip 注意
URL 后面不要有 `/completions` 或 `/chat/completions` 等后缀，直接填入基础 API 地址即可。
:::

---

## 翻译质量不满意

### 问题描述

翻译结果质量不理想，有错译或漏译。

### 原因

1. 使用了免费但质量较低的服务
2. PDF 格式复杂（如扫描版、双栏）
3. 专业术语较多

### 解决方案

1. **更换高质量服务**
   - 使用 [deepseek](/zh/guide/configuration.md#deepseek) 或 [aliyunDashScope](/zh/guide/configuration.md#llm-api-配置)
   - 这些服务翻译质量更好

2. **检查 PDF 质量**
   - 确保不是扫描版 PDF（如果是需要先 OCR）
   - 扫描版 PDF 需要用其他工具进行 OCR 处理

3. **调整引擎设置**
   - 尝试切换 pdf2zh 和 pdf2zh_next 引擎
   - 调整引擎的相关参数

4. **人工校对**
   - 任何机器翻译都无法保证 100% 准确
   - 重要内容建议人工校对

---

## siliconflowfree 漏翻译

### 问题描述

使用 siliconflowfree 服务时，有些内容没有被翻译。

### 原因

siliconflowfree 是免 Key 服务，可能存在漏翻译的情况。

### 解决方案

1. **这是已知限制**
   - 免费服务可能会漏翻译一些内容
   - 如果需要高质量翻译，请选择其他服务

2. **更换服务**
   - 配置自己的 API Key 使用付费服务
   - 或使用 openailiked 配置其他兼容服务

3. **重新翻译**
   - 有时候重新翻译一次可以改善结果
