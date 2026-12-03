# Attachment titles and Zotero file renaming

PDF2zh renames the attachment display title. Zotero file renaming changes the disk filename. Selecting Zotero's option to show filenames in the item list displays filenames instead of our titles.

Use `{author}-{year}-{titlePrefix}[$5]-{service}-{type}`. `{author}` and `{firstCreator}` use Zotero's creator summary, including multiple creators when appropriate. Missing values are empty; literal separators remain. A prefix without an explicit count retains the saved count (initially 20). Counts split on whitespace; titles without spaces stay whole. Names are case-sensitive camelCase. Unknown fields and invalid counts currently remain literal.

Zotero uses double braces, for example <code v-pre>{{ firstCreator suffix=" - " }}{{ year suffix=" - " }}{{ title truncate="100" }}</code>. Its truncate parameter counts characters, not words. These syntaxes are not currently interchangeable.

A future separate Zotero-template mode with a preview dialog could delegate bibliographic fields to Zotero and supply service/type locally. This needs version checks, invalid-template handling and filename collision testing. The native getFileBaseNameFromItem API accepts a template and attachmentTitle, not arbitrary additional variables. We do not modify global renaming rules or write translation metadata to parent items: one paper can have many translated attachments with distinct services and output types.

[Official Zotero documentation](https://www.zotero.org/support/file_renaming) · [Native implementation](https://github.com/zotero/zotero/blob/main/chrome/content/zotero/xpcom/attachments.js)
