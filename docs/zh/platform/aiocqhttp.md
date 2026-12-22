# 接入 OneBot v11 协议实现

> [!TIP]
> 如果您打算将 AstrBot 接入 QQ，推荐使用 [QQ 官方机器人（WebSockets）](./qqofficial/websockets.md)，由 QQ 官方推出，更稳定，支持一键扫码登录。

OneBot 是一个**聊天机器人应用接口标准**，旨在统一不同聊天平台上的机器人应用开发接口。

AstrBot 支持接入所有适配了 OneBotv11 反向 Websockets（AstrBot 做服务器端）的机器人协议端。

下文给出一些常见的 OneBot v11 协议实现端项目。

- [OneDisc](https://github.com/ITCraftDevelopmentTeam/OneDisc) (连接到 Discord)
- [Tele-KiraLink](https://github.com/Echomirix/Tele-KiraLink) (连接到 Telegram)

请参阅对应的协议实现端项目的部署文档。

## 1. 配置 OneBot v11

1. 进入 AstrBot 的 WebUI
2. 点击左边栏 `机器人`
3. 点击机器人列表上方的 `创建机器人`
4. 选择 `OneBot v11`

在出现的表单中，填写：

- ID(id)：随意填写，仅用于区分不同的消息平台实例。
- 启用(enable): 勾选。
- 反向 WebSocket 主机地址：请填写你的机器的 IP 地址，一般情况下请直接填写 `0.0.0.0`
- 反向 WebSocket 端口：填写一个端口，默认为 `6199`。
- 反向 Websocket Token：只有当协议实现端的网络配置中启用了 token 时才需填写。

点击 `保存`。

## 2. 配置协议实现端

请参阅对应的协议实现端项目的部署文档。

一些注意点：

1. 协议实现端需要支持 `反向 WebSocket` 实现，及 AstrBot 端作为服务端，实现端作为客户端。
2. `反向 WebSocket` 的 URL 为 `ws(s)://<your-host>:6199/ws`。

### go-cqhttp 文件收发

- 将 go-cqhttp 的 `message.post-format` 设为 `array`。AstrBot 可从文件消息段或 `group_upload` 通知收到群附件。同一次上传同时通过这两种形式上报时，附件只处理一次。私聊离线文件依赖协议端上报 `offline_file` 通知。
- 发送群文件或私聊文件时，AstrBot 分别调用 `upload_group_file` 和 `upload_private_file`。HTTP(S) 文件先由 go-cqhttp 下载到它的本地缓存。两个进程无法共用本地文件路径时，将 OneBot v11 机器人的「go-cqhttp 文件回调地址」设为 go-cqhttp 可访问的 AstrBot WebUI 基础地址。留空时使用全局 `callback_api_base`。

## 3. 验证

前往 AstrBot WebUI 的 `数据与日志` -> `日志`，如果出现 ` aiocqhttp(OneBot v11) 适配器已连接。` 蓝色的日志，说明连接成功。如果没有，若干秒后出现` aiocqhttp 适配器已被关闭` 则为连接超时（失败），请检查配置是否正确。
