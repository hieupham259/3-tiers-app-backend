# Plan: Deploy backend lần đầu lên AWS (development)

Ngày khởi tạo: 2026-05-31
Người soạn: dev_tools_04@maxflowtech.com
Trạng thái: chờ thực thi

> **Ràng buộc thực thi**: KHÔNG dùng AWS CLI cho bất kỳ thao tác nào.
> Mọi xác minh và thay đổi state trên AWS đều làm qua **AWS Management Console**
> (https://console.aws.amazon.com). Mọi smoke test ứng dụng làm bằng cách **mở URL
> trong trình duyệt**.

---

## 1. Bối cảnh

Repo `3-tiers-app-backend` chưa từng được deploy. Infra repo `3-tiers-app-infrastructure`
đã `terraform apply` cho môi trường `development`, mọi resource cloud đã tồn tại nhưng
**chưa có code chạy thực sự**. ECS service `development-backend` hiện đang ở trạng thái
deployment FAILED do `CannotPullContainerError` (ECR repo rỗng nên task không pull được
image `:latest` mà Terraform set ở revision đầu của task definition).

Workflow `.github/workflows/deploy.yml` vừa được tạo (cùng commit với plan này) — nó sẽ
xử lý vòng đời deploy bình thường, nhưng plan này tập trung vào **lần đầu** vì có 2 gap
phải xử lý ngoài workflow trước khi nó chạy thành công.

## 2. Trạng thái hiện tại của hệ thống

| Thành phần | Trạng thái | Ghi chú |
|---|---|---|
| VPC, subnets, IGW, route tables | OK (do TF apply) | Public + private subnets ở `us-east-1a/b/c` |
| ALB `development-alb` + target group `development-tg` | OK | Listener HTTP:80 forward (chưa có ACM) |
| ECS cluster `development-3-tiers-app` | OK | Container Insights enabled |
| ECS service `development-backend` | **FAILED deployment** | desired=1, running=0, lỗi `CannotPullContainerError` |
| ECS task definition `development-backend:1` | OK nhưng vô dụng | Trỏ vào `<ecr>:latest` (image không tồn tại) |
| ECR `3-tiers-app-backend-development` | OK nhưng **rỗng** | IMMUTABLE, scan-on-push enabled |
| RDS `development-postgres` | OK | PostgreSQL 16.4, `db.t3.micro`, single-AZ |
| Secrets Manager `/3-tiers-app/development/rds/credentials` | Metadata OK, **value chưa được inject** | `aws_secretsmanager_secret_version` không nằm trong TF |
| CloudWatch log group `/ecs/development-backend` | OK | retention 30 ngày |
| IAM `gha-backend-deploy` (OIDC) | OK | Tạo bởi bootstrap CFN, trust mọi context từ repo backend |
| IAM `3-tiers-app-development-task-exec` + `-task` | OK | Tạo bởi `modules/iam-app-roles` |
| GitHub Environment `development` trong repo backend | **Chưa tạo** | Cần `AWS_ACCOUNT_ID`, `AWS_REGION` |
| Backend Docker image trong ECR | **Chưa có** | Sẽ do workflow build & push |
| Bảng `items` trong RDS | **Chưa có** | Sẽ do alembic chạy ở one-shot task |

## 3. Mục tiêu (Definition of Done)

Lần thực thi plan này coi là thành công khi **tất cả** kiểm tra qua Console + trình duyệt sau pass:

- [ ] ECS Console: service `development-backend` có Running tasks = Desired tasks (>=1)
- [ ] EC2 Console → Target Groups: `development-tg` có ít nhất 1 target với Health status = `healthy`
- [ ] Trình duyệt: `http://<alb-dns>/health` trả JSON `{"status":"ok",...}`
- [ ] Trình duyệt: `http://<alb-dns>/ready` trả JSON `{"status":"ready"}` (xác nhận DB connectivity)
- [ ] Trình duyệt: `http://<alb-dns>/api/v1/items` trả `[]` (xác nhận bảng `items` tồn tại)
- [ ] Trình duyệt: `http://<alb-dns>/docs` mở được Swagger UI
- [ ] CloudWatch Logs Console: log group `/ecs/development-backend` có log stream mới với log uvicorn startup
- [ ] ECS Console → Deployments tab: chỉ còn 1 deployment với status PRIMARY và rolloutState COMPLETED

## 4. Phụ thuộc trước khi thực thi

### 4.1 Công cụ trên máy
- Trình duyệt web (Chrome / Firefox / Edge) đã đăng nhập AWS Console của account dev
- `git` (commit & push code)
- `gh` GitHub CLI (tùy chọn — có thể thay bằng GitHub web UI)
- PowerShell hoặc Bash (chỉ cần cho `git push` và mở URL)

### 4.2 Thông tin cần thu thập trước
| Thông tin | Lấy ở đâu (Console) |
|---|---|
| `AWS_ACCOUNT_ID` của dev | Console góc trên phải — click vào username → hiển thị "Account ID" 12 chữ số |
| `RDS_MASTER_PASSWORD` (plain text) | GitHub Environment Secret `RDS_MASTER_PASSWORD` của repo infra (Settings → Environments → development → Secrets), hoặc password manager nội bộ. **KHÔNG** ghi vào bất kỳ file nào. |
| DNS của ALB | Console → EC2 → Load Balancers → `development-alb` → tab Description → "DNS name" |

### 4.3 Quyền IAM tối thiểu cho người chạy plan
Tài khoản IAM hoặc SSO user dùng để login Console cần:
- ReadOnlyAccess (xem được mọi resource)
- `secretsmanager:PutSecretValue` trên secret `/3-tiers-app/development/rds/credentials` (cho Step 2)
- Quyền update ECS service (chỉ dùng nếu phải làm Step 6 cleanup)

Workflow GitHub Actions tự assume role `gha-backend-deploy` qua OIDC — không cần cấp credential dài hạn cho nó.

## 5. Các bước thực thi (theo thứ tự nghiêm ngặt)

### Step 1 — Pre-flight check qua Console (5 phút, không thay đổi state)

Mục tiêu: xác nhận trạng thái hệ thống khớp với assumption của plan trước khi can thiệp.

#### 1.1 Đúng AWS account
- Mở https://console.aws.amazon.com → đăng nhập
- Góc trên phải Console hiển thị tên user + Account ID. So sánh Account ID với account dev đã biết.
- Nếu lệch account → đăng xuất, đổi sang account dev. **Đừng tiếp tục với sai account.**

#### 1.2 ECS service tồn tại và đang fail
- Console → tìm "ECS" → mở Elastic Container Service
- Vùng (region) phải là **N. Virginia (us-east-1)** — chọn ở góc trên phải nếu chưa đúng
- Sidebar → "Clusters" → click `development-3-tiers-app`
- Tab "Services" → click `development-backend`
- Tab "Events": xác nhận có dòng error gần nhất chứa `CannotPullContainerError ... manifest for ...:latest not found`
- Trên cùng trang service hiển thị: Desired tasks = 1, Running tasks = 0, Pending tasks = 0 hoặc 1

#### 1.3 ECR repo tồn tại và rỗng
- Console → tìm "ECR" → mở Elastic Container Registry
- Sidebar → "Repositories" (Private) → click `3-tiers-app-backend-development`
- Tab "Images" phải hiển thị **"No images"** hoặc bảng trống

#### 1.4 Secret tồn tại nhưng chưa có version
- Console → tìm "Secrets Manager"
- Click secret `/3-tiers-app/development/rds/credentials`
- Mục "Secret value" trên trang detail → click "Retrieve secret value"
- Nếu hiện thông báo dạng `Failed to retrieve` hoặc `No secret value found for AWSCURRENT` → đúng giả định, **chưa có version**
- Nếu hiện được giá trị JSON với 4 keys (username, password, dbname, port) → secret đã được inject từ trước → **skip Step 2**

#### 1.5 OIDC role gha-backend-deploy đã tồn tại
- Console → tìm "IAM" → Roles
- Search box gõ `gha-backend-deploy`
- Phải hiển thị role với tên đúng. Click vào để xem trang detail → Tab "Trust relationships" phải có `Federated: arn:aws:iam::<account>:oidc-provider/token.actions.githubusercontent.com` và condition match `repo:<org>/3-tiers-app-backend:*`
- Nếu **không có** role này → bootstrap CFN của infra repo chưa deploy. **STOP**, làm việc với infra repo trước khi tiếp tục.

**Stop condition của Step 1**: nếu bất cứ kiểm tra nào lệch giả định, dừng lại và đối chiếu với người
sở hữu infra repo trước khi tiếp tục. Đừng cố sửa Terraform-managed resource từ plan này.

### Step 2 — Inject value cho Secrets Manager qua Console (gap #2, 3 phút)

Mục tiêu: bơm JSON `{username, password, dbname, port}` vào secret `/3-tiers-app/development/rds/credentials`
theo đúng shape mà `app/config.py:DBCredentials` parse.

**Trước khi làm**: chuẩn bị sẵn `RDS_MASTER_PASSWORD` đúng giá trị mà Terraform đã set trên RDS instance.
Nếu sai password thì secret bơm vào hợp lệ về shape nhưng app sẽ fail `password authentication failed`
khi connect DB.

#### 2.1 Mở secret trên Console
- Console → Secrets Manager → click `/3-tiers-app/development/rds/credentials`

#### 2.2 Set value (chọn 1 trong 2 cách)

**Cách A — Plaintext JSON (khuyến nghị, rõ ràng nhất)**:
1. Trong mục "Secret value" → click "Retrieve secret value" → "Edit" (hoặc "Set secret value" nếu chưa có version nào)
2. Chọn radio "Plaintext"
3. Paste JSON dưới đây (thay `<RDS_MASTER_PASSWORD>` bằng password thực):
   ```json
   {"username":"app_admin","password":"<RDS_MASTER_PASSWORD>","dbname":"appdb","port":5432}
   ```
4. Click "Save"

**Cách B — Key/value pairs (UI nhập từng field)**:
1. Trong mục "Secret value" → "Edit" / "Set secret value"
2. Chọn radio "Other type of secret"
3. Thêm 4 cặp key/value:
   | Key | Value |
   |---|---|
   | `username` | `app_admin` |
   | `password` | `<RDS_MASTER_PASSWORD>` |
   | `dbname` | `appdb` |
   | `port` | `5432` |
4. Click "Save"

> **Lưu ý**: ở cách B, Console lưu `port` dưới dạng string `"5432"`. App dùng Pydantic V2 với
> `port: int` nên sẽ tự ép kiểu string → int, vẫn hoạt động. Tuy nhiên Cách A (plaintext) cho
> output deterministic hơn nên ưu tiên dùng.

#### 2.3 Verify trên Console
- Sau khi Save, trang secret hiển thị:
  - "Version Id" mới (UUID)
  - "Staging labels" = `AWSCURRENT`
- Click "Retrieve secret value" lại để xác nhận content đọc được đúng shape JSON.

### Step 3 — Tạo GitHub Environment + Variables (5 phút, làm trên GitHub UI)

Mục tiêu: cấu hình `AWS_ACCOUNT_ID` và `AWS_REGION` để workflow tự build ARN của OIDC role.

1. Truy cập repo backend trên GitHub → `Settings` → `Environments` → `New environment`
2. Tạo environment tên đúng `development` (phải khớp tên branch — workflow dùng `${{ github.ref_name }}`)
3. Trong environment vừa tạo, mục `Environment variables` → `Add variable` cho từng cái:

   | Name | Value |
   |---|---|
   | `AWS_ACCOUNT_ID` | Account ID đã lấy ở Step 1.1 (12 chữ số) |
   | `AWS_REGION` | `us-east-1` |

4. (Tùy chọn cho production sau này) Bật `Required reviewers` cho environment `production` để có gate
   manual approval, và `Deployment branches → Selected branches → production` để chỉ cho phép deploy
   từ branch `production`.

**Không cần** tạo secret nào — workflow dùng OIDC, không cần access key.

### Step 4 — Trigger workflow lần đầu (15–20 phút, tự động)

Có 2 cách trigger, chọn 1.

#### 4.A Push lên branch `development`

```powershell
cd D:\code\terraform-3-tiers-app\3-tiers-app-backend
git checkout development   # tạo nếu chưa có: git checkout -b development
# (đảm bảo .github/workflows/deploy.yml và notes/plans/... đã được commit)
git push -u origin development
```

#### 4.B Hoặc dispatch qua GitHub UI (an toàn hơn cho lần đầu)

1. Mở repo backend trên GitHub → tab "Actions"
2. Sidebar trái chọn workflow "deploy"
3. Click button "Run workflow" góc phải
4. Branch: `development`
5. `skip_migration`: để **unchecked** (false) — cần chạy migration cho lần đầu
6. Click "Run workflow"

#### Theo dõi tiến độ

- Tab "Actions" → click vào run đang chạy → xem từng job và step real-time
- Hoặc nếu có `gh` CLI: `gh run watch -R <org>/3-tiers-app-backend`

**Diễn biến mong đợi** (mỗi job ~ thời gian):

| Job | Thời gian | Kết quả mong đợi |
|---|---|---|
| `test` | 2-3 phút | ruff + mypy + pytest đều pass (test dùng aiosqlite in-memory, không cần AWS) |
| `build-and-push` | 3-5 phút | Image SHA-tagged được push lên ECR. Verify qua ECR Console: tab Images của repo có 1 entry mới với tag là 12 ký tự đầu của commit SHA |
| `deploy → Register new task definition revision` | <30s | Tạo revision 2 trỏ vào `<ecr>:<sha>`. Verify: ECS Console → Task definitions → `development-backend` → list có "Revision 2" |
| `deploy → Run database migration` | 1-2 phút | One-shot Fargate task chạy `alembic upgrade head`, exit code 0. Log ở CloudWatch group `/ecs/development-backend` |
| `deploy → Update ECS service` | 5-8 phút | `update-service --force-new-deployment`, đợi `services-stable`. ECS supersedes failed deployment cũ, rollout task mới với revision 2. |
| `deploy → Deployment summary` | <5s | Step summary hiện ra image, task def, environment |

**Workflow xử lý gap #1 ngầm**: vì task definition revision 2 trỏ vào `<sha>` (image vừa push), không
còn phụ thuộc `:latest`. Failed deployment cũ (revision 1 ↔ `:latest`) sẽ bị superseded ngay khi
`update-service` được gọi — không cần dọn tay.

### Step 5 — Verification qua Console + trình duyệt (5 phút)

#### 5.1 Service đã stable (ECS Console)
- Console → ECS → Clusters → `development-3-tiers-app` → Services → `development-backend`
- Trên cùng trang phải hiển thị:
  - Status: **ACTIVE**
  - Desired tasks: **1**
  - Running tasks: **1**
  - Pending tasks: **0**
- Tab "Deployments": chỉ có 1 deployment với:
  - Status: **PRIMARY**
  - Rollout state: **COMPLETED**
  - Task definition: revision 2 (hoặc cao hơn nếu đã deploy nhiều lần)
- Tab "Tasks": có 1 task với:
  - Last status: **RUNNING**
  - Health status: **HEALTHY**
  - Task definition: `development-backend:2`

#### 5.2 Target trong ALB healthy (EC2 Console)
- Console → EC2 → sidebar trái "Target Groups" → click `development-tg`
- Tab "Targets":
  - Có ít nhất 1 row
  - Cột "Health status" = **healthy**
  - Cột "Port" = 8080

#### 5.3 Lấy ALB DNS name (EC2 Console)
- Console → EC2 → sidebar "Load Balancers" → click `development-alb`
- Tab "Description" → field "DNS name" — copy giá trị (dạng `development-alb-xxxxxxxx.us-east-1.elb.amazonaws.com`)
- Lưu URL trên vào tab notes / clipboard cho các bước sau

#### 5.4 Smoke test qua trình duyệt
Mở từng URL dưới đây trong trình duyệt (thay `<alb-dns>` bằng DNS name từ 5.3):

| URL | Kỳ vọng |
|---|---|
| `http://<alb-dns>/health` | JSON `{"status":"ok","version":"0.1.0","environment":"development"}` |
| `http://<alb-dns>/ready` | JSON `{"status":"ready"}` — xác nhận DB connectivity |
| `http://<alb-dns>/api/v1/items` | JSON `[]` — xác nhận bảng `items` tồn tại và rỗng |
| `http://<alb-dns>/docs` | Swagger UI hiển thị 3 endpoints: `/health`, `/ready`, `/api/v1/items` |

> Nếu trình duyệt báo HTTPS warning / cảnh báo "Not Secure" → bình thường, hiện tại ALB chỉ có
> listener HTTP:80 (chưa có ACM cert). Dùng `http://` không phải `https://`.

#### 5.5 Smoke test CRUD qua Swagger UI
- Mở `http://<alb-dns>/docs`
- Click endpoint `POST /api/v1/items` → "Try it out"
- Trong "Request body" paste:
  ```json
  {"name":"smoke","description":"first item after deploy"}
  ```
- Click "Execute"
- Response phải là HTTP 201 với body chứa `"id":1, "name":"smoke", ...`
- Quay lại mở `http://<alb-dns>/api/v1/items` trên trình duyệt → list có 1 phần tử

#### 5.6 Verify log trên CloudWatch (Console)
- Console → CloudWatch → sidebar trái "Log groups" → click `/ecs/development-backend`
- Tab "Log streams": có ít nhất 2 stream:
  - 1 stream cho task migration (`ecs/backend/<task-id-migration>`) — chứa output của `alembic upgrade head`
  - 1 stream cho task service đang chạy (`ecs/backend/<task-id-service>`) — chứa log uvicorn startup + JSON access log
- Click stream của service → kéo xuống cuối → thấy log dạng:
  ```
  INFO:     Started server process [1]
  INFO:     Uvicorn running on http://0.0.0.0:8080
  {"event":"app.startup","environment":"development","version":"0.1.0",...}
  ```

Khi cả 6 phần 5.1–5.6 đều đúng kỳ vọng → Step 5 done.

### Step 6 — Manual cleanup (chỉ dùng nếu Step 4 fail nhiều lần)

Nếu workflow fail và service ở trạng thái khó hồi phục (rất hiếm vì `update-service --force-new-deployment`
đã xử lý), có thể buộc service scale về 0 rồi 1 để reset deployment state qua ECS Console. **Đừng làm
nếu không cần.**

#### 6.1 Scale service xuống 0
- Console → ECS → cluster `development-3-tiers-app` → service `development-backend`
- Click button "Update service" (góc phải trên)
- Mục "Desired tasks" → đổi từ `1` thành `0`
- Cuộn xuống cuối → click "Update"

#### 6.2 Đợi service settle
- Quay lại trang service → tab "Tasks" → đợi đến khi list trống (no tasks)
- Tab "Deployments" → đợi deployment hiện tại chuyển sang state ổn định (không còn rollout đang chạy)

#### 6.3 Scale lại lên 1 với force new deployment
- Click "Update service" lần nữa
- Mục "Desired tasks" → đổi từ `0` thành `1`
- Tích checkbox "Force new deployment"
- Mục "Task definition" → revision: chọn revision mới nhất (`development-backend:2` hoặc cao hơn)
- Cuộn xuống cuối → click "Update"
- Quay về Step 5 verify lại.

## 6. Lưu đồ phụ thuộc các Step

```
Step 1 (preflight qua Console)
   |
   v
Step 2 (secret value qua Console) ----+
                                      |
Step 3 (GitHub env vars qua GitHub UI)-+
                                      |
                                      v
                                  Step 4 (workflow auto-run)
                                      |
                                      v
                                  Step 5 (verify qua Console + trình duyệt)
                                      |
                                      v
                                  DONE

Step 6: chỉ dùng khi recovery, không nằm trên happy path
```

Step 2 và Step 3 độc lập nhau, có thể làm song song. Cả hai **bắt buộc** xong trước Step 4.

## 7. Troubleshooting (Console-based)

### 7.1 Workflow fail ở job `test`
- `ruff check` hoặc `mypy` báo lỗi: sửa code, không bypass. Đừng nới CI để qua.
- `pytest` fail: thường do thay đổi schema. Check `tests/conftest.py` xem fixture có đồng bộ với model không.
- Xem chi tiết error trong tab Actions → run → job `test` → step bị fail (expand log).

### 7.2 Workflow fail ở job `build-and-push`
- `docker login` fail → vào IAM Console → role `gha-backend-deploy` → tab "Permissions" → kiểm tra có
  inline policy `ecr-ecs-deploy` với action `ecr:GetAuthorizationToken` không.
- `docker push` báo tag conflict → SHA này đã từng push (ECR IMMUTABLE). Push commit mới, không re-run cùng SHA.

### 7.3 Job `deploy → Run database migration` fail
- Mở ECS Console → cluster → Tab "Tasks" → đổi filter sang "Stopped" → click task migration vừa fail
- Trang detail của task hiển thị mục "Stopped reason":
  - Nếu chứa `ResourceInitializationError ... unable to pull secrets`:
    - Secret value chưa được inject hoặc sai shape → quay lại Step 2.
    - Task exec role không có `GetSecretValue` trên secret ARN → vấn đề infra repo.
  - Nếu chứa `Essential container in task exited` với exit code != 0:
    - Alembic fail (password sai, hoặc network không thông).
    - Mở CloudWatch Logs → `/ecs/development-backend` → stream `ecs/backend/<task-id-migration>` để
      xem stderr cụ thể của alembic.

### 7.4 `wait services-stable` timeout trong job `deploy → Update ECS service`
- ECS Console → service → tab "Events": tìm dòng gần nhất bắt đầu bằng `service ... has reached`
  hoặc `(service ...) failed to ...`
- Nếu deployment circuit breaker rollback → task mới start nhưng `/health` fail trong 60s startPeriod.
  Check CloudWatch Logs của task mới (log stream chứa task-id của task bị rollback).
- Nguyên nhân thường gặp: app crash khi parse env var thiếu/sai → đọc log uvicorn để biết lỗi chính xác.

### 7.5 `/health` trả 200 nhưng `/ready` trả 500
- App không connect được DB. Nguyên nhân thường gặp:
  - Password trong secret không khớp RDS instance password.
  - RDS chưa accept connection: Console → RDS → DB instance `development-postgres` → field "Status"
    phải là **Available**. Nếu là **Creating** / **Backing-up** / **Modifying** → đợi.
  - `DB_HOST` env var trong task definition sai format. Mở ECS Console → Task definitions →
    `development-backend:2` → tab "Container" → list "Environment variables" → giá trị của `DB_HOST`
    phải dạng `<rds-endpoint>:5432`.

### 7.6 `/ready` OK nhưng `/api/v1/items` trả 500
- Bảng `items` chưa tồn tại → migration không chạy (Step 4 dispatch với `skip_migration=true`?)
  → trigger lại workflow với `skip_migration` để **unchecked**.

### 7.7 Trình duyệt báo "This site can't be reached" với ALB DNS
- ALB chưa active: EC2 Console → Load Balancers → `development-alb` → field "State" phải là `active`
- ALB security group không mở 80 inbound từ 0.0.0.0/0: EC2 Console → Security Groups → `development-alb-sg`
  → tab "Inbound rules" — kiểm tra có rule HTTP/80 source `0.0.0.0/0`
- DNS chưa propagate: đợi 1-2 phút sau khi ALB tạo lần đầu.

## 8. Rollback strategy

Lần này là **first deploy** nên không có version trước để rollback về. Nếu deploy thất bại không
khắc phục được:

- Workflow chỉ tạo thêm task definition revision và push image lên ECR — không phá hủy gì.
- ECS service có thể bị stuck ở failed deployment, dùng Step 6 (Console) để reset.
- ECR image SHA-tagged không xóa được dễ dàng (IMMUTABLE không cho push lại cùng tag) — không cần dọn,
  để đó cũng không tốn nhiều storage. ECR lifecycle policy sẽ tự dọn theo retention rule.

Sau lần deploy thành công đầu tiên, rollback về version trước = qua ECS Console:
1. Service → Update service
2. Task definition revision → chọn revision cũ
3. Tích "Force new deployment"
4. Update

## 9. Review checklist (đánh dấu sau khi xong)

- [ ] Step 1: preflight pass, không có surprise
- [ ] Step 2: secret value injected, retrieve được JSON đúng shape qua Console
- [ ] Step 3: GitHub Environment `development` có 2 vars `AWS_ACCOUNT_ID` + `AWS_REGION`
- [ ] Step 4: workflow chạy đến hết, tất cả job ✓
- [ ] Step 5.1–5.6: tất cả verify qua Console + trình duyệt đều pass
- [ ] Cập nhật README backend repo mục "Deploying to ECS Fargate" để bỏ dòng "currently scaffold only"
- [ ] Ghi lại task definition revision number của deploy đầu (làm baseline cho rollback) — chụp screenshot
      hoặc note lại trong ticket nội bộ

## 10. Việc tiếp theo (out of scope của plan này)

- Tạo plan tương tự cho `production` (cần Required Reviewers, manual gate, có thể tách workflow).
- Thêm `ci.yml` riêng cho PR (test only, không deploy).
- Mở rộng `gha-backend-deploy` role để có `logs:GetLogEvents` → workflow tự fetch log migration khi fail.
- Auto rotation password RDS: tích hợp Secrets Manager rotation Lambda với RDS, app sẽ đọc version
  mới mỗi lần task start (đã hỗ trợ vì task def `secrets` resolve at provision time).
- Bật ALB HTTPS listener (cần ACM cert + DNS record) — hiện đang HTTP:80 do `terraform.tfvars` chưa
  cấu hình ACM cert.
