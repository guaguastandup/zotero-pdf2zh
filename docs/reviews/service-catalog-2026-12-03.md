# 翻译服务核对（2026-12-03）

对照 PyPI 最新发布版 pdf2zh-next 2.10.2、本地安装的同版本 `translate_engine_model.py` 和上游 main 同名文件。两个源码文件本次逐字节一致。未调用真实付费 API。

- 现有 Server 服务映射的全部字段均存在于上游模型；没有需要批量改名的字段。`openai_send_temprature` 是上游保留的拼写，不能自行更正。
- 更新插件候选配置：智谱补充 `glm-4.7-flash`、修正 BigModel 地址；ModelScope 修正为上游使用的推理地址；Qwen-MT 候选改为翻译模型。
- 从 pdf2zh_next 菜单移除 Argos（上游没有对应 Settings）；旧版引擎菜单不变。
- Bing、Google 仍有 Settings，但上游已列为弃用服务，保留旧配置兼容，不推荐新用户选用。
- 上游的 CLITranslator 尚未接入插件。其 `clitranslator_command`、`clitranslator_timeout`、`clitranslator_postprocess_command` 需要单独设计命令配置与版本兼容，不作为普通 API 服务直接加入。
- 新增缺少激活 API Key 的提示，不拦截翻译；Server 端凭据无法由插件据此判断，因此提示允许忽略。免 Key 和本地服务不要求填写 Key；免费额度或免费模型不等于免 Key。

来源：[上游服务模型](https://github.com/PDFMathTranslate/PDFMathTranslate-next/blob/main/pdf2zh_next/config/translate_engine_model.py)、[上游支持政策](https://github.com/PDFMathTranslate/PDFMathTranslate-next/blob/main/docs/en/advanced/Documentation-of-Translation-Services.md)、[PyPI](https://pypi.org/project/pdf2zh-next/)。
