# fuckZHS API 参考文档

## 调用时序总览

```
登录 (passport.zhihuishu.com)
  │
  └─ Polymas 认证 (cloudapi.polymas.com)
       │
       └─ 拉课程列表
            ├─ ① Polymas queryStudentCourse  → AI课 + SPOC共享课
            └─ ② Hike getMyCourseList         → 共享课（去重补漏）
                 │
                 └── 用户选课
                      │
                      ├─ Polymas AI 课刷课
                      │    findStudyLibraryByCourseId → queryTree
                      │    → 对每个视频: event_track → report_progress × N
                      │
                      └─ Hike 共享课刷课
                           queryResourceMenuTree
                           → 对每个视频: stuViewFile → saveStuStudyRecord × N
```

---

## 一、登录阶段

### 1.1 密码登录

#### ① GET 建立会话

```
GET https://passport.zhihuishu.com/login
    ?service=https://onlineservice-api.zhihuishu.com/login/gologin
```

| 方向 | 说明 |
|------|------|
| 请求 | 无参数 |
| 响应 | HTML 页面，服务器设置初始 Session Cookie |

---

#### ② POST 验证账号密码

```
POST https://passport.zhihuishu.com/user/validateAccountAndPassword
Content-Type: application/x-www-form-urlencoded
```

**请求 (form)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `account` | string | 智慧树账号（手机号或邮箱） |
| `password` | string | 密码（明文） |

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | int | `1`=通过, `-2`=密码错, `-4`=触发验证码, `-9`=需要短信验证 |
| `uuid` | string | 用户唯一标识（status=1 时） |
| `pwd` | string | 一次性登录密码（status=1 时） |

---

#### ③ GET 检查额外验证

```
GET https://appcomm-user.zhihuishu.com/app-commserv-user/userInfo/checkNeedAuth
    ?uuid={uuid}
```

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `rt.needAuth` | bool | `true` 表示需要额外安全验证（如异地登录） |

---

#### ④ GET 完成登录

```
GET https://passport.zhihuishu.com/login
    ?account={username}
    &pwd={one_time_pwd}
    &validate=0
```

| 方向 | 说明 |
|------|------|
| 请求 | Query 参数 |
| 响应 | 302 重定向，Set-Cookie 写入 `CASLOGC`、`CASTGC` 等 |

---

### 1.2 二维码登录

#### ① GET 获取二维码

```
GET https://passport.zhihuishu.com/qrCodeLogin/getLoginQrImg
```

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `qrToken` | string | 二维码 Token，用于后续状态轮询 |
| `img` | string | Base64 编码的 PNG 图片数据 |

---

#### ② GET 轮询扫码状态（每 0.5 秒）

```
GET https://passport.zhihuishu.com/qrCodeLogin/getLoginQrInfo
    ?qrToken={qr_token}
```

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | int | `-1`=未扫码, `0`=已扫未确认, `1`=已确认, `2`=过期, `3`=取消 |
| `msg` | string | 状态描述（如扫码者信息） |
| `oncePassword` | string | 一次性登录密码（status=1 时返回） |

---

#### ③ GET 完成登录

```
GET https://passport.zhihuishu.com/login
    ?pwd={oncePassword}
```

同密码登录步骤④。

---

## 二、Polymas 认证

### 2.1 验证 / 获取 Token

```
GET https://cloudapi.polymas.com/teachingCenterAi/user/getLoginUserInfo
```

**请求头（二选一）**
| 方式 | Header |
|------|--------|
| Bearer Token | `Authorization: Bearer <token>` + `Cookie: ai-poly=<token>` |
| CAS Cookie | `Cookie: CASLOGC=xxx; CASTGC=xxx`（复制自登录会话） |

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `code` | string | `"200"` 表示成功 |
| `data.zhsUid` | string | 智慧树用户 ID → 存为 `self.uid` |
| `data.userId` | string | Polymas 用户 nid → 存为 `self.user_nid` |

---

### 2.2 Token 获取策略（四级）

```
1. 内存中已有 Token → 验证有效性 → 有效则直接返回
2. 从 polymas_token.json 读取 → 校验 uid 归属 → 验证有效性
3. 通过 CAS SSO 自动获取（复制 CASLOGC/CASTGC 到 .polymas.com 域）
4. 提示用户手动从浏览器开发者工具复制 Bearer Token
```

---

## 三、拉取课程列表

### 3.1 Polymas 课程列表

```
POST https://cloudapi.polymas.com/student-course/student/index/queryStudentCourse
Content-Type: application/json
```

**请求 (JSON body)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `keyword` | string | 搜索关键词，空字符串=不筛选 |
| `term` | string | 学期筛选，空字符串=不筛选 |
| `schoolId` | string | 学校 ID，默认 `sGDwgZaYFK` |
| `status` | int | `0`=未开始, `1`=进行中, `2`=已结束 |
| `page` | int | 页码，从 1 开始 |
| `size` | int | 每页条数，默认 24 |

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `success` | bool | 是否成功 |
| `data.list[]` | array | 课程列表 |
| `data.list[].courseId` | string | 课程 ID |
| `data.list[].courseName` | string | 课程名称 |
| `data.list[].courseType` | string | `hikeAiCourse`=AI 课, `spocCourse`=共享课 |
| `data.list[].studentClasses[].classId` | string | 班级 ID |

---

### 3.2 Hike 课程列表

```
POST https://hikeservice.zhihuishu.com/student/course/aided/getMyCourseList
    ?uuid={uuid}
    &data={ISO时间}
```

**请求 (query params)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `uuid` | string | 从 Cookie CASLOGC 中提取的用户 UUID |
| `data` | string | ISO 8601 格式时间，如 `2026-05-28T08:00:00.000Z` |

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `result.startInngcourseList[]` | array | 进行中课程列表（API 拼写是 Inng 不是 Ing） |
| `result.startInngcourseList[].courseId` | string | 课程 ID |
| `result.startInngcourseList[].courseName` | string | 课程名称 |

---

## 四、刷课 — Polymas AI 课

### 4.1 获取图书馆文件夹 ID

```
GET https://cloudapi.polymas.com/teacher-course/library/course/findStudyLibraryByCourseId
    ?courseId={course_id}
```

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `success` | bool | 是否成功 |
| `data` | string | 图书馆文件夹 ID（失败时回退用 courseId） |

---

### 4.2 获取课程目录树

```
POST https://cloudapi.polymas.com/student-course/study/student/resource/queryTree
Content-Type: application/json
```

**请求 (JSON body)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `libraryFolderId` | string | 上一步获取的文件夹 ID |
| `classId` | string | 班级 ID |

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `success` | bool | 是否成功 |
| `data[]` | array | 根节点列表（递归树结构） |
| `data[].nodeId` | string | 节点 ID |
| `data[].type` | int | `1`=文件夹, `2`=文件 |
| `data[].isFinished` | bool | 是否已完成 |
| `data[].completePercentage` | float | 完成百分比 (0-100) |
| `data[].detail.title` | string | 节点名称 |
| `data[].detail.classify` | string | `folder`=目录, `file`=文件 |
| `data[].detail.bizSuffix` | string | 文件后缀（`mp4`/`avi`/`mov`/`flv` 为视频） |
| `data[].detail.ext` | string | JSON 字符串，含 `duration`（视频时长，秒） |
| `data[].children[]` | array | 子节点列表（type=1 时有） |

---

### 4.3 事件追踪（开始学习）

```
POST https://cloudapi.polymas.com/event-tracking/api/eventTracking/send
Content-Type: application/json
```

**请求 (JSON body)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `eventTrackingList[].courseId` | string | 课程 ID |
| `eventTrackingList[].term` | int | 学期代码，如 `20262` |
| `eventTrackingList[].eventCode` | string | 事件类型 `online_learning.study_resource` |
| `eventTrackingList[].userType` | string | 用户角色 `student` |
| `eventTrackingList[].properties.studyTime` | string | 学习时间 `yyyy/MM/dd HH:mm` |
| `eventTrackingList[].properties.id` | string | 资源 ID（nodeId） |
| `eventTrackingList[].properties.classId` | string | 班级 ID |
| `eventTrackingList[].properties.userNid` | string | Polymas 用户 nid |

> 响应忽略，即发即忘（fire-and-forget）。异常静默处理。

---

### 4.4 上报学习进度（循环调用）

```
POST https://cloudapi.polymas.com/student-course/study/student/record/report
Content-Type: application/json
```

**请求 (JSON body)** — 每次步进 30 秒
| 字段 | 类型 | 说明 |
|------|------|------|
| `resourceId` | string | 资源 ID（nodeId） |
| `courseId` | string | 课程 ID |
| `startWatchTime` | int | 本次上报的开始时间点（秒） |
| `endWatchTime` | int | 本次上报的结束时间点（秒） |
| `studyTotalTime` | int | 本次学习时长 = endWatchTime - startWatchTime |
| `startDate` | string | 学习开始时间 `yyyy-MM-dd HH:mm:ss` |
| `endDate` | string | 学习结束时间 `yyyy-MM-dd HH:mm:ss` |
| `clientType` | string | 客户端标识 `Windows` |

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `success` | bool | 是否成功 |
| `data.completeRate` | float | 课程完成率 (0-100) |

> 每轮最多重试 3 次（间隔 2s / 4s）。rate >= 90% 时标记该视频完成。

---

## 五、刷课 — Hike 共享课

### 5.1 获取课程目录树

```
POST https://studyresources.zhihuishu.com/studyResources/stuResouce/queryResourceMenuTree
    ?courseId={course_id}
```

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `rt` | object | 根节点（递归树结构） |
| `rt.name` | string | 节点名称 |
| `rt.id` | string | 文件 ID（叶子节点） |
| `rt.dataType` | int/null | `3`=视频, `null`=测验, 其他=文档 |
| `rt.totalTime` | int | 视频总时长（秒） |
| `rt.studyTime` | int | 已学习时长（秒） |
| `rt.childList` | array/null | 子节点列表（目录节点有，叶子为 null） |

---

### 5.2 标记开始观看

```
POST https://studyresources.zhihuishu.com/studyResources/stuResouce/stuViewFile
    ?courseId={course_id}
    &fileId={file_id}
```

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `rt` | object | 文件播放信息（视频 URL、时长、类型等） |

---

### 5.3 保存学习记录（循环调用）

```
GET https://hike-teaching.zhihuishu.com/stuStudy/saveStuStudyRecord
    ?uuid={uuid}
    &courseId={course_id}
    &fileId={file_id}
    &studyTotalTime={played-prev}
    &startWatchTime={prev}
    &endWatchTime={played}
    &startDate={start_ms}
    &endDate={now_ms}
    &signature={md5_hex}
    &_={anti_cache_ts}
```

**请求 (query params)** — 每次步进 30 秒，带 MD5 签名
| 字段 | 类型 | 说明 |
|------|------|------|
| `uuid` | string | 用户 UUID |
| `courseId` | string | 课程 ID |
| `fileId` | string | 文件 ID |
| `studyTotalTime` | int | 本次学习时长（秒） |
| `startWatchTime` | int | 上次上报时间点（秒） |
| `endWatchTime` | int | 当前播放时间点（秒） |
| `startDate` | int | 开始学习日期（毫秒时间戳） |
| `endDate` | int | 结束时间（毫秒时间戳） |
| `signature` | string | MD5 签名 = `md5(sorted_params_string + salt)` |
| `_` | int | 防缓存时间戳（毫秒） |

**签名算法**
```
params = {uuid, courseId, fileId, studyTotalTime, startWatchTime, endWatchTime, startDate, endDate}
sorted_str = "courseId=xxx&endDate=xxx&..."   // 按 key 字母序排列，值均为字符串
signature = md5(sorted_str + 固定salt)
```

**响应 (JSON)**
| 字段 | 类型 | 说明 |
|------|------|------|
| `rt` | int | 服务端确认的学习时长（秒）。`None` 表示上报异常 |
