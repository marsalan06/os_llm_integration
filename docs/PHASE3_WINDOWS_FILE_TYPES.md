# Phase 3 Windows File Type Catalog

This catalog covers common Windows-native formats, everyday documents and
media, and formats used by development and specialist apps. It is a planning
inventory. Windows applications can register new extensions, and files can
also have custom extensions or no extension. Use an explicit allowlist for
each operation and return an unsupported-format result when no handler is
available. [Windows file types](https://learn.microsoft.com/en-us/windows/win32/shell/fa-file-types)
· [Common Windows extensions](https://support.microsoft.com/en-gb/windows/experience/storage-filemanagement/common-file-name-extensions-in-windows)

## Format Inventory

| Family | Extensions or filenames | Phase 3 treatment |
|---|---|---|
| Plain text and markup | `.txt`, `.text`, `.md`, `.markdown`, `.rst`, `.adoc`, `.org`, `.tex`, `.log`, `.nfo`, `.asc` | First read candidates. Evaluate diff-based writes for ordinary text and markup. |
| Tabular and structured text | `.csv`, `.tsv`, `.psv`, `.json`, `.jsonl`, `.ndjson`, `.xml`, `.xsd`, `.yaml`, `.yml`, `.toml` | First read candidates. Validate syntax or structure for writes where applicable. |
| Configuration and extensionless text | `.ini`, `.cfg`, `.conf`, `.properties`, `.editorconfig`, `.gitignore`, `.gitattributes`, `README`, `LICENSE`, `Dockerfile`, `Makefile` | Evaluate text handling by extension or known filename. Review credential-bearing configuration, such as `.env`, separately. |
| Source code and web assets | `.py`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`, `.tsx`, `.html`, `.htm`, `.css`, `.scss`, `.vue`, `.svelte`, `.java`, `.kt`, `.cs`, `.fs`, `.vb`, `.c`, `.h`, `.cpp`, `.hpp`, `.go`, `.rs`, `.rb`, `.php`, `.swift`, `.sql`, `.r`, `.lua`, `.dart`, `.asm`, `.s` | Evaluate as source text. Code execution and multi-file coding workflows follow the Stage 4 plan. |
| Windows scripts and administrative definitions | `.ps1`, `.psm1`, `.psd1`, `.bat`, `.cmd`, `.vbs`, `.vbe`, `.jse`, `.wsf`, `.hta`, `.reg`, `.inf`, `.manifest`, `.lnk`, `.url`, `.rdp`, `.library-ms`, `.search-ms`, `.scf`, `.website` | Deferred. Each family needs its own handling rules before support. |
| Word processing, publishing, and ebooks | `.pdf`, `.xps`, `.oxps`, `.docx`, `.doc`, `.dotx`, `.dot`, `.rtf`, `.odt`, `.wpd`, `.pub`, `.epub`, `.mobi`, `.azw3`, `.chm`, `.djvu` | Evaluate bounded read-only extraction for PDF and DOCX first. Other handlers remain candidates. |
| Spreadsheets and slides | `.xlsx`, `.xls`, `.xlsb`, `.xltx`, `.xlt`, `.ods`, `.pptx`, `.ppt`, `.ppsx`, `.pps`, `.potx`, `.odp` | Evaluate read-only cell and slide extraction for XLSX and PPTX after the text baseline. |
| Macro-enabled documents and add-ins | `.docm`, `.dotm`, `.xlsm`, `.xlam`, `.xla`, `.xll`, `.xltm`, `.pptm`, `.potm`, `.ppsm`, `.ppam` | Deferred. Any future extraction needs a passive reader and an explicit format policy. |
| Notes, email, and calendar | `.one`, `.onepkg`, `.eml`, `.msg`, `.mbox`, `.pst`, `.ost`, `.ics`, `.vcf` | Deferred candidates. Evaluate message bodies, attachments, and personal data as separate concerns. |
| Raster, camera, and vector images | `.png`, `.jpg`, `.jpeg`, `.gif`, `.bmp`, `.dib`, `.tif`, `.tiff`, `.webp`, `.avif`, `.heic`, `.heif`, `.ico`, `.cur`, `.raw`, `.dng`, `.cr2`, `.cr3`, `.nef`, `.arw`, `.svg`, `.wmf`, `.emf`, `.psd`, `.ai`, `.eps` | Media research candidates. Evaluate static image decoding and dimension limits. The screenshot shortcut has its own research track. |
| Audio and subtitles | `.wav`, `.mp3`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.opus`, `.wma`, `.aif`, `.aiff`, `.mid`, `.midi`, `.srt`, `.vtt`, `.ass`, `.m3u`, `.m3u8` | Evaluate subtitles as text. Audio decoding and transcription follow separate research. |
| Video and animation | `.mp4`, `.m4v`, `.mov`, `.avi`, `.mkv`, `.webm`, `.wmv`, `.mpeg`, `.mpg`, `.mts`, `.m2ts`, `.3gp`, `.flv`, `.swf` | Deferred media candidates. A future reader needs duration and frame limits. |
| Archives and compressed files | `.zip`, `.7z`, `.rar`, `.tar`, `.gz`, `.tgz`, `.bz2`, `.tbz2`, `.xz`, `.txz`, `.zst`, `.cab`, `.arj`, `.lz4` | Deferred. Evaluate archive listing, member selection, and decompression budgets separately. |
| Installers and application packages | `.msi`, `.msp`, `.mst`, `.msix`, `.msixbundle`, `.appx`, `.appxbundle`, `.appinstaller`, `.application`, `.nupkg`, `.vsix`, `.whl`, `.jar` | Deferred metadata candidates. Installer launch and package execution stay outside Phase 3 file handling. |
| Binaries, drivers, and debugging | `.exe`, `.dll`, `.sys`, `.ocx`, `.scr`, `.cpl`, `.com`, `.efi`, `.lib`, `.obj`, `.pdb`, `.dmp`, `.mdmp`, `.mui`, `.cat` | Deferred metadata candidates. Binary execution, loading, and patching stay outside this plan. |
| Diagnostics, registry, and Windows metadata | `.evtx`, `.evt`, `.etl`, `.blg`, `.hiv`, `.pol`, `.admx`, `.adml`, `NTUSER.DAT`, `SYSTEM`, `SOFTWARE`, `SAM`, `NTUSER.DAT.LOG1` | Deferred specialist readers. Treat protected OS data as a separate capability. |
| Disk images, containers, and backups | `.iso`, `.img`, `.vhd`, `.vhdx`, `.avhdx`, `.vmdk`, `.vdi`, `.wim`, `.esd`, `.swm`, `.ffu`, `.bak`, `.bkf`, `.bin`, `.dat` | Deferred. Generic suffixes such as `.bin` and `.dat` require a recognized format before parsing. Mounting stays outside this plan. |
| Databases and analytics | `.db`, `.sqlite`, `.sqlite3`, `.mdb`, `.accdb`, `.edb`, `.mdf`, `.ldf`, `.dbf`, `.parquet`, `.avro`, `.orc`, `.arrow`, `.feather` | Deferred format-specific candidates. Opening a database later needs an explicit read-only path and result limits. |
| CAD, diagrams, and 3D | `.dwg`, `.dxf`, `.vsdx`, `.vsd`, `.drawio`, `.svg`, `.stl`, `.step`, `.stp`, `.iges`, `.igs`, `.obj`, `.fbx`, `.gltf`, `.glb`, `.blend` | Deferred specialist candidates. Some suffixes, such as `.obj`, occur in unrelated formats. |
| Fonts and design resources | `.ttf`, `.otf`, `.ttc`, `.woff`, `.woff2`, `.fon`, `.ani`, `.ase`, `.aseprite`, `.sketch`, `.fig` | Deferred metadata candidates. |
| Geospatial, scientific, and medical | `.geojson`, `.kml`, `.kmz`, `.shp`, `.gpx`, `.gpkg`, `.nc`, `.h5`, `.hdf5`, `.mat`, `.fits`, `.npy`, `.npz`, `.dcm`, `.nii`, `.nii.gz` | Deferred specialist candidates. Evaluate sensitive data handling and file-family dependencies. |
| Model and ML artifacts | `.gguf`, `.safetensors`, `.onnx`, `.pt`, `.pth`, `.ckpt`, `.tflite`, `.pkl`, `.joblib` | Deferred metadata candidates. Model loading follows the Ollama workflow. |
| Certificates, keys, and secrets | `.cer`, `.crt`, `.der`, `.p7b`, `.p7c`, `.pfx`, `.p12`, `.pem`, `.key`, `.kdbx`, `.ppk`, `.env`, `id_rsa`, `id_ed25519` | Exclude from generic model context. Any future credential handling needs its own scope. |

Open XML documents and macro-enabled variants have different handling needs.
Windows binaries and installer families also have their own format rules.
[Office Open XML extensions](https://support.microsoft.com/en-us/office/vba/open-xml-formats-and-file-name-extensions)
· [Windows PE format](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format)
· [Windows Installer extensions](https://learn.microsoft.com/en-us/windows/win32/msi/windows-installer-file-extensions)
· [MSIX documentation](https://learn.microsoft.com/en-us/windows/msix/)

## Windows Path and Storage Cases

- Scope the first handlers to approved regular local files and their default
  data streams. Keep existing checks for file identity and directory traversal.
- Give directories, symbolic links, junctions, mount points, cloud placeholders,
  alternate data streams, devices, network shares, mapped drives, and protected
  files their own policy. Return the appropriate unsupported or access result
  under the current policy. [Windows names and namespaces](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)
  · [Reparse points](https://learn.microsoft.com/en-us/windows/win32/fileio/reparse-points)
  · [NTFS streams](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-fscc/c54dec26-1551-4d3a-a0ea-4fa40f848eb3)

## Phase 3 Rollout

1. **Extend the text baseline.** Add an explicit first allowlist, starting with
   `.txt`, `.md`, `.log`, `.csv`, `.tsv`, and `.json` as candidates. Test large
   files, encoding, cancellation, and the model context budget before widening it.
2. **Validate each read handler.** Check extension or known filename and confirm
   content or container structure where practical. Return a clear error for
   unsupported, malformed, encrypted, mismatched, or oversized input. Choose
   candidate parsers after offline and 8 GB Windows testing.
3. **Add writes per format.** Start with formats that can preserve encoding and
   line endings. Preview the exact diff, validate the result and file revision,
   and test interrupted writes and restoration. Treat Office and PDF extraction
   as read-only research candidates for this phase.
