# claude-session-sync

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platform: macOS and Windows](https://img.shields.io/badge/platform-macOS%20%7C%20Windows-lightgrey.svg)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)

[English](README.md) | **Tiếng Việt**

Giữ cho danh sách hội thoại Claude Code trong app Claude Desktop vẫn hiển thị đầy đủ sau
khi bạn đổi tài khoản Anthropic trên cùng một máy tính.

Đây là bản dịch. Nếu hai bản khác nhau, [bản tiếng Anh](README.md) là bản chuẩn.

> [!WARNING]
> **Hội thoại sẽ đi qua ranh giới giữa các tài khoản.** Sau khi đồng bộ, một hội thoại
> bắt đầu bằng tài khoản này (ví dụ tài khoản công ty) có thể được mở và tiếp tục bằng
> bất kỳ tài khoản nào khác đã đăng nhập trên máy. Khi tiếp tục, nội dung cũ của hội
> thoại được gửi qua tài khoản kia. Nếu tổ chức của bạn yêu cầu dữ liệu chỉ nằm trong
> tài khoản của họ, đừng dùng tool này trên máy đó. Không có tuỳ chọn loại trừ một tài
> khoản.

> [!NOTE]
> **Không chính thức.** Dự án không liên kết với Anthropic, không được Anthropic xác nhận
> hay hỗ trợ. "Claude" là nhãn hiệu của Anthropic. Tool dựa vào cấu trúc thư mục không
> được công bố và có thể thay đổi sau bất kỳ bản cập nhật nào của app, nên có thể ngừng
> hoạt động. Bạn tự chịu rủi ro khi dùng.

## Bắt đầu nhanh

1. Đăng nhập Claude Desktop ít nhất một lần bằng từng tài khoản của bạn.
2. Tải repo này (**Code > Download ZIP**) rồi giải nén, hoặc clone:

   ```bash
   git clone https://github.com/itshoang2024/claude-session-sync.git
   ```

3. Bấm đúp vào file dành cho hệ điều hành của bạn. Hãy làm từ Finder hoặc File Explorer,
   đừng làm từ bên trong Claude Desktop, vì app sẽ được khởi động lại.

   | Hệ điều hành | Bấm đúp vào |
   |---|---|
   | macOS | `sync-sessions.command` |
   | Windows | `sync-sessions.cmd` |

4. Claude Desktop khởi động lại. Mọi tài khoản giờ đều liệt kê mọi hội thoại.

> [!TIP]
> Muốn xem trước những gì sẽ thay đổi mà không ghi gì, hãy [chạy thử](#dùng-từ-terminal)
> trước. Mỗi lần chạy thật đều sao lưu trước khi ghi, và bạn có thể [hoàn tác](#hoàn-tác).

Không cần cài gì thêm: macOS dùng Python có sẵn của hệ thống (`/usr/bin/python3`, thuộc
Xcode Command Line Tools), còn Windows dùng Windows PowerShell 5.1 có sẵn.

## Cách hoạt động

Với mỗi hội thoại Claude Code, Claude Desktop lưu hai thứ. Transcript (nội dung hội
thoại) dùng chung cho mọi tài khoản. Mục chỉ mục, thứ app dùng để dựng danh sách hội
thoại, thì lưu riêng cho từng tài khoản.

```mermaid
flowchart LR
    S(["claude-session-sync"]) -.->|"chép các mục còn thiếu"| A["Chỉ mục của tài khoản A<br/>tiêu đề và con trỏ"]
    S -.->|"chép các mục còn thiếu"| B["Chỉ mục của tài khoản B<br/>tiêu đề và con trỏ"]
    A -->|trỏ tới| T[("Transcript<br/>dùng chung cho mọi tài khoản")]
    B -->|trỏ tới| T
```

Khi bạn đăng nhập bằng tài khoản khác, app đọc chỉ mục của tài khoản đó. Các hội thoại
còn lại vẫn nằm trên đĩa nhưng không được liệt kê. Tool này chép các mục chỉ mục vào thư
mục của mọi tài khoản. Nó không bao giờ sửa hay xoá transcript.

| | Tài khoản A liệt kê | Tài khoản B liệt kê |
|---|---|---|
| Trước | 12 hội thoại | 3 hội thoại |
| Sau khi đồng bộ và mở lại app | 15 hội thoại | 15 hội thoại |

## Một lần chạy trông như thế nào

Một lần chạy thử trên máy có hai tài khoản. Tên và ID ở đây là dữ liệu giả, ID tài khoản
đã được rút gọn.

```text
$ python3 claude-session-sync.py sync --dry-run
[sync] index : ~/Library/Application Support/Claude/claude-code-sessions
[sync] trans : ~/.claude/projects
[sync] 2 accounts, 4 distinct sessions
[sync] copy    a1b2c3d4-...: Draft release notes   [/Users/you/code/webshop]
[sync] copy    e5f6a7b8-...: Fix login redirect loop   [/Users/you/code/webshop]
[sync] update  e5f6a7b8-...: Refactor payment tests   [transcript c3000000 -> c9000000]
[ ok ] dry run: would copy 2, update 1, leave 4, deleted-here 1
```

| Từ | Nghĩa |
|---|---|
| `copy` | Tài khoản chưa có hội thoại này. Nó nhận thêm mục chỉ mục. |
| `update` | Tài khoản có mục cũ hơn. Một tài khoản khác đã tiếp tục hoặc tua lại (rewind) hội thoại, nên mục được làm mới. |
| `leave` / `unchanged` | Đã mới nhất. |
| `deleted-here` | Bạn đã xoá hội thoại này ở tài khoản đó, nên nó không được chép lại vào đó. |

## Dùng từ terminal

App chỉ đọc chỉ mục lúc khởi động, nên các hội thoại vừa chép sẽ hiện ra sau khi mở lại
app. Một lần chạy có khởi động lại app sẽ đóng mọi phiên Claude Code đang mở trong app.

### macOS

Xem các tài khoản và hội thoại, không ghi gì:

```bash
python3 claude-session-sync.py list
```

Xem trước một lần đồng bộ:

```bash
python3 claude-session-sync.py sync --dry-run
```

Đồng bộ và khởi động lại app:

```bash
python3 claude-session-sync.py sync --restart-app
```

### Windows

Xem các tài khoản và hội thoại, không ghi gì:

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode List
```

Xem trước một lần đồng bộ:

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -DryRun
```

Đồng bộ và khởi động lại app:

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -RestartApp
```

### Chế độ

| macOS | Windows | Tác dụng |
|---|---|---|
| `list` | `-Mode List` | Hiện mọi tài khoản, tổ chức và phiên. Dấu `!` đánh dấu mục có transcript đã mất. Không ghi gì. |
| `sync` | `-Mode Sync` | Chép các mục chỉ mục vào thư mục của mọi tài khoản. Đây là mặc định. |
| `backup` | `-Mode Backup` | Sao lưu toàn bộ cây chỉ mục. |
| `restore` | `-Mode Restore` | Khôi phục bản sao lưu mới nhất, hoặc bản bạn chỉ định. |
| `watch` | `-Mode Watch` | Chạy liên tục và đồng bộ vài giây sau khi app ghi một mục chỉ mục. |

### Tuỳ chọn

| macOS | Windows | Tác dụng |
|---|---|---|
| `--dry-run` | `-DryRun` | In ra những gì sẽ làm, không ghi gì. |
| `--restart-app` | `-RestartApp` | Khởi động lại Claude Desktop quanh lần đồng bộ. |
| `--force` | `-Force` | Cập nhật cả mục mà bản mới hơn chỉ khác thời điểm mở gần nhất hoặc tiêu đề. |
| `--include-orphans` | `-IncludeOrphans` | Chép cả mục có transcript đã mất. Các mục này mở ra trống. |
| `--no-backup` | `-NoBackup` | Bỏ qua bản sao lưu trước lần ghi đầu tiên. |
| `--backup-name TÊN` | `-BackupName TÊN` | Bản sao lưu cần khôi phục, ví dụ `20260727-102953`. |
| `--keep-backups N` | `-KeepBackups N` | Số bản sao lưu được giữ lại. Mặc định 20. |
| `--debounce N` | `-DebounceSeconds N` | `watch`: số giây chờ sau một thay đổi. Mặc định 5. |
| `--install-agent` | `-InstallTask` | Tự chạy đồng bộ mỗi lần đăng nhập máy. |
| `--uninstall-agent` | `-UninstallTask` | Gỡ việc tự chạy đó. |

## Một lần đồng bộ làm gì

- **Chép** một mục vào mọi tài khoản chưa có nó.
- **Cập nhật** một mục đã có khi bản của tài khoản khác có hoạt động hội thoại mới hơn.
  Điều này quan trọng sau khi tua lại: app tạo một file transcript mới, và chỉ tài khoản
  đã tua lại trỏ chỉ mục sang file đó. Nếu không cập nhật, các tài khoản khác vẫn mở
  transcript cũ, vốn dừng ở lượt bị tua lại. Việc cập nhật giữ nguyên thiết lập kết nối
  và công cụ riêng của tài khoản đích.
- **Bỏ qua** mục có file transcript không còn tồn tại, trừ khi bạn yêu cầu chép cả mục mồ côi.
- **Không khôi phục hội thoại đã xoá.** Việc xoá cũng không lan sang tài khoản khác: các
  tài khoản khác vẫn giữ mục của mình.
- **Không bao giờ xoá** mục chỉ mục hay transcript.
- **Sao lưu** toàn bộ cây chỉ mục trước lần ghi đầu tiên của mỗi lần chạy, và giữ 20 bản
  mới nhất.

## Hoàn tác

Mỗi lần chạy có ghi đều sao lưu trước. Để quay về bản mới nhất, chạy lệnh dành cho hệ
điều hành của bạn rồi mở lại app.

**macOS**

```bash
python3 claude-session-sync.py restore
```

**Windows**

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Restore
```

Lệnh khôi phục chép bản sao lưu đè lên chỉ mục hiện tại. Nó không gỡ các mục được thêm
sau thời điểm sao lưu.

## Tự động hoá

Chọn một trong hai cách.

### Cách 1: đồng bộ lúc đăng nhập máy

Cách nhẹ nhất. Phù hợp với thói quen đổi tài khoản rồi mở lại app.

**macOS**

```bash
python3 claude-session-sync.py --install-agent
```

**Windows**

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -InstallTask
```

Thiết lập này trỏ tới vị trí hiện tại của script, nên hãy chạy lại sau khi bạn chuyển thư
mục. Gỡ bằng `--uninstall-agent` (macOS) hoặc `-UninstallTask` (Windows).

### Cách 2: đồng bộ liên tục

Để `watch-sessions.command` (macOS) hoặc `watch-sessions.cmd` (Windows) chạy. Hội thoại
mới được chép trong vài giây, nên chúng đã nằm sẵn trong thư mục của tài khoản kia trước
khi bạn đổi tài khoản.

## Xử lý sự cố

| Hiện tượng | Cách xử lý |
|---|---|
| Lệnh đồng bộ báo đã chép, nhưng danh sách trong app không đổi. | App chỉ đọc chỉ mục lúc khởi động. Thoát hẳn app (Cmd+Q trên macOS, biểu tượng ở khay hệ thống trên Windows) rồi mở lại, hoặc dùng tuỳ chọn khởi động lại. |
| `only 1 account folder(s) found` | Thư mục của một tài khoản chỉ có sau lần đăng nhập đầu tiên. Đăng nhập một lần bằng tài khoản còn lại rồi đồng bộ lại. |
| `account ... has no org folder yet` | Mở Claude Desktop một lần bằng tài khoản đó rồi đồng bộ lại. |
| macOS không cho mở file `.command`. | Cho phép trong System Settings > Privacy & Security, hoặc chạy lệnh từ Terminal. Nếu file chưa có quyền chạy, chạy `chmod +x *.command` một lần. |
| `Claude Desktop did not quit` | App đang chờ một việc gì đó. Tự thoát app rồi đồng bộ lại. |
| Một hội thoại mở ra trống. | File transcript của nó đã mất. `list` đánh dấu các mục này bằng `!`. Chúng chỉ được chép khi bạn yêu cầu chép mục mồ côi. |
| Một hội thoại đã xoá không quay lại. | Đúng thiết kế. Xem `deleted-here` ở trên. |
| Ở một tài khoản, hội thoại dừng ở điểm cũ hơn. | Hội thoại đã được tua lại hoặc tiếp tục ở tài khoản khác. Đồng bộ lại để làm mới mục. |
| `session store not found` | Chưa từng dùng Claude Code trong Claude Desktop trên máy này, hoặc một bản cập nhật app đã đổi cấu trúc thư mục. |
| Một mục đã đồng bộ trở về trạng thái cũ sau khi bạn thoát app. | Claude Desktop có thể ghi lại các mục chỉ mục khi thoát. Hãy đồng bộ sau khi đã đóng app, hoặc dùng tuỳ chọn khởi động lại. |

Đừng mở cùng một hội thoại ở hai cửa sổ app cùng lúc: cả hai tài khoản đều ghi vào một
transcript dùng chung.

## Tham khảo

<details>
<summary>Vị trí các file</summary>

### macOS

| Thứ gì | Ở đâu |
|---|---|
| Transcript | `~/.claude/projects/<encoded-cwd>/<cliSessionId>.jsonl`, hoặc `$CLAUDE_CONFIG_DIR/projects` khi biến đó được đặt |
| Chỉ mục phiên | `~/Library/Application Support/Claude/claude-code-sessions/<accountId>/<orgId>/local_<sessionId>.json` |
| Dấu đã xoá | `deleted_<sessionId>` nằm cạnh các mục chỉ mục |
| Sao lưu | `~/Library/Application Support/Claude/claude-code-sessions-backups/<yyyyMMdd-HHmmss>` |
| Launch agent | `~/Library/LaunchAgents/local.claude-session-sync.plist`, log ở `~/Library/Logs/claude-session-sync.log` |

### Windows

| Thứ gì | Ở đâu |
|---|---|
| Transcript | `%USERPROFILE%\.claude\projects\<encoded-cwd>\<cliSessionId>.jsonl`, hoặc `%CLAUDE_CONFIG_DIR%\projects` khi biến đó được đặt |
| Chỉ mục phiên | `<ClaudeData>\claude-code-sessions\<accountId>\<orgId>\local_<sessionId>.json` |
| Dấu đã xoá | `deleted_<sessionId>` nằm cạnh các mục chỉ mục |
| Sao lưu | `<ClaudeData>\claude-code-sessions-backups\<yyyyMMdd-HHmmss>` |
| Scheduled task | `ClaudeSessionSync` |

`<ClaudeData>` tuỳ vào cách Claude Desktop được cài. Khi app được cài dạng gói MSIX,
Windows chuyển hướng các thao tác ghi vào `%APPDATA%\Claude` sang vùng lưu trữ riêng của
gói, nên cùng một thư mục có hai tên:

- Nhìn từ bên trong gói, ví dụ một phiên Claude Code do app khởi chạy:
  `%APPDATA%\Claude`
- Nhìn từ bên ngoài, ví dụ File Explorer, terminal thông thường hoặc Task Scheduler:
  `%LOCALAPPDATA%\Packages\Claude_<publisherId>\LocalCache\Roaming\Claude`

Script tự tìm đúng thư mục và ưu tiên dạng thứ hai, nên nó chạy giống nhau ở trong lẫn
ngoài gói. `-Mode List` in ra đường dẫn đã dùng. Thư mục `.claude` không bị chuyển hướng.

</details>

<details>
<summary>Khác biệt giữa script macOS và Windows</summary>

| | macOS | Windows |
|---|---|---|
| Thứ tự khởi động lại | Thoát app trước (chờ tối đa 30 giây), đồng bộ, rồi mở lại | Đồng bộ, rồi buộc đóng mọi tiến trình của app và mở lại |
| `watch` | Kiểm tra chỉ mục mỗi giây một lần | Dùng bộ theo dõi hệ thống file |
| Chạy lúc đăng nhập | Launch agent | Scheduled task |
| Kiểm thử tự động | Có | Không |

</details>

<details>
<summary>Chi tiết của một lần cập nhật</summary>

Một mục được cập nhật khi bản của tài khoản khác có `lastActivityAt` muộn hơn. Toàn bộ
mục được thay thế, trừ ba khoá mô tả tài khoản đang đăng nhập chứ không mô tả hội thoại:
`remoteMcpServersConfig`, `enabledMcpTools` và `toolSurfaceSnapshot`. Ba khoá này giữ giá
trị riêng của tài khoản đích.

Nếu một tài khoản thuộc nhiều tổ chức, mục mới được đưa vào thư mục tổ chức mà tài khoản
đó dùng gần đây nhất.

</details>

## Giới hạn

- Tool không đăng nhập, không đổi tài khoản, không chia sẻ thông tin đăng nhập và không
  thay đổi giới hạn sử dụng nào. Nó chỉ chép các mục chỉ mục trên máy.
- Bạn tự kiểm tra xem việc dùng nhiều tài khoản có được điều khoản của Anthropic và chính
  sách của tổ chức bạn cho phép hay không.
- Script Windows được kiểm thử ít hơn script macOS.

## Kiểm thử

Script macOS có bộ kiểm thử chạy trên một thư mục home giả tạm thời. Nó không đụng tới dữ
liệu Claude thật của bạn.

```bash
python3 -m unittest discover -s tests -v
```

## Giấy phép

[MIT](LICENSE)
