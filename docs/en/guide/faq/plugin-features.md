# Plugin Features

::: tip Coming Soon
English documentation is under construction. Please switch to Chinese for complete documentation.
:::

## Scanned PDF detected, translation failed

**Cause**: pdf2zh/pdf2zh_next does not provide OCR functionality directly.

**Solution**: Use other tools to OCR the scanned PDF first, then translate with the plugin.

## Translation Options

- **Translate PDF** - Generate translated PDF
- **Crop PDF** - Crop at 1/2 width for mobile reading
- **Compare PDF** - Left original, right translation
- **Crop-Compare** - For double-column papers

## Known issues in current main builds {#known-issues}

| Symptom | What to do |
|---|---|
| Translation keeps waiting after a Server restart | Check the Server task list, history and translated/ directory. A restart clears the task records and the plugin may wait for three hours. Import an existing result, or confirm the job stopped and produced no result before resubmitting a potentially billable request. |
| Bing or Google ignores a setting | In pdf2zh_next, “only include translated pages” and an explicit pool size of one may be ignored. If needed, try a one-page PDF with SiliconFlowFree or another configured provider. Use QPS to control request rate. |
| The managed environment becomes unavailable during concurrent jobs | If the two engines use different managers (uv and Conda), let the other job finish and retry the failed job alone. If it still fails, inspect that engine’s environment. |
| Cropping fails for a long filename | The crop suffix can push a valid filename past the filesystem limit. Keep the original attachment and crop a copy with a shorter name. |
| The API settings table shows an empty value | The preview can display false or zero as blank. Open the configuration editor to check the stored value. |
