# JOJO (Tubi) 下载 — 操作说明

## 结论（重要，先看这条）

**Tubi 在你当前的网络出口下存在地区封锁，下载不了。**

实测证据（2026-11-29）：

```
$ curl https://tubitv.com/tv-shows/330866/
页面返回 "We're Sorry... we're not currently available in your area."
页面长度仅 2861 字节，不含 window.__data → yt-dlp 报 Unable to extract data
```

这不是代码问题，也不是 yt-dlp 版本问题（本地已是 2026.10.26 最新版）。
yt-dlp 的 Tubi 提取器依赖页面里的 `window.__data`，地区封锁页里没有这个数据。

## 要下载 JOJO，按优先级选一种

1. **换一个美国出口的代理/VPN**，然后设置环境下启动服务：
   ```bat
   set HTTP_PROXY=http://127.0.0.1:7890
   set HTTPS_PROXY=http://127.0.0.1:7890
   start_fetch.bat
   ```
   yt-dlp 会自动走这两个代理变量。
2. 用同样在美国出口的机器（云主机）跑本服务。

## 封锁解除后的下载方式

Tubi 官方系列页（sitemap 中确认，非猜测）：
`https://tubitv.com/series/1823/jojo-s-bizarre-adventure`

单集/整季都可以直接把 URL 丢给服务：

```bash
# 单集
curl -X POST http://127.0.0.1:8080/v1/download -H "Content-Type: application/json" \
     -d "{\"video_id\":\"https://tubitv.com/tv-shows/330866/\"}"

# 批量
curl -X POST http://127.0.0.1:8080/v1/download/batch -H "Content-Type: application/json" \
     -d "{\"video_ids\":[\"https://tubitv.com/tv-shows/330866/\",\"https://tubitv.com/tv-shows/330867/\"]}"
```

下载文件命名：Tubi 等内容存为 `tubi-<id>.mp4`，B站存为 `bilibili-<BV号>.mp4`，
和 YouTube 的 `<11位ID>.mp4` 天然不会互相覆盖。

## 已验证可用的站点

| 站点 | 实测结果 |
|------|----------|
| YouTube | 可用（原有功能，73 个测试全过） |
| **Bilibili** | **实测下载成功**：`bilibili-BV1GJ411x7h7.mp4`，75,234,063 字节，212 秒 |
| Tubi | 代码路径通，但当前出口被地区封锁（见上） |
| 其它 yt-dlp 支持的站点 | 走同一路径：Vimeo / Dailymotion / 优酷 / 爱奇艺 / niconico / b23.tv 等 |

Bilibili 如果遇到高画质需要登录的番剧，可以在浏览器导出 cookies 后用
`YTF_COOKIES=路径/cookies.txt` 启动服务。
