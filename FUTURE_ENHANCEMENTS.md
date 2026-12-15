# Future enhancements

Ideas we've looked at and parked. Each entry says where things stand today, what the options are, and what we'd need to decide before building.

## View Excel attachments inside the app

**Today (15 Dec 2026):** Excel (.xlsx) attachments are download-only. Anyone who can open the idea can download the original, and each download is recorded in the audit log as `idea.attachment_downloaded`. PDFs, images and PowerPoint (.pptx, converted to PDF with LibreOffice) open in the view-only viewer with a watermark.

**Why Excel isn't shown as pages:** printing a workbook to PDF breaks wide sheets across pages, drops hidden tabs and loses formulas, so the result is hard to read.

**AWS has no ready-made viewer.** Amazon WorkDocs could preview Office files in the browser, but AWS shut it down on 25 April 2025. The only AWS-based option is running LibreOffice in Lambda, which gives the same PDF result we turned down.

### Option 1: Built-in grid viewer (recommended)

The server reads the workbook (openpyxl) and sends each sheet's cells to the app. The app shows a read-only grid with sheet tabs and the viewer's name and the time watermarked across it, like the existing document viewer.

- **Pros:** no new service or cost. Files stay in our S3 bucket. It keeps the view-only rule, and download stays a separate, audited option.
- **Cons:** charts, images, shapes and conditional formatting won't show. Formulas show the values from the last time the file was saved in Excel, not recalculated ones.
- **To decide:** how large a sheet to show before asking people to download (rows × columns), and whether to show basic formatting (bold, fills, number formats) or values only.

### Option 2: Microsoft 365 preview

Copy each workbook to SharePoint or OneDrive with Microsoft Graph and show Microsoft's preview link (`POST /drives/{driveId}/items/{itemId}/preview`) in a frame. We already sign people in with Microsoft.

- **Pros:** the workbook looks like real Excel, including charts and formatting.
- **Cons:** files leave AWS for Microsoft 365. We can't add our watermark. Microsoft says the preview link shouldn't be shared, but anyone who has it can open the file. Calls to the preview API have to go through our backend, because calling it from the browser fails with CORS errors. According to an unofficial community answer, the preview has no Excel ribbon or formula bar and opens on the last sheet.
- **To decide:** IT needs to register the app, choose a SharePoint site or SharePoint Embedded container, and agree to copying idea files into Microsoft 365. We'd also need to check licensing.

### References

- [The Register: Amazon kills WorkDocs](https://www.theregister.com/2024/04/26/amazon_kills_workdocs/)
- [Amazon WorkDocs FAQ](https://aws.amazon.com/workdocs/faq)
- [Microsoft Graph: driveItem preview](https://learn.microsoft.com/en-us/graph/api/driveitem-preview)
- [SharePoint Embedded: using file preview](https://learn.microsoft.com/en-us/sharepoint/dev/embedded/tutorials/using-file-preview)
