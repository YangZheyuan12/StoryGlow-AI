# 工作流原包索引

以下六个文件仅统一了外部文件名。下表可按文件名、节点和连线数识别版本。V1 至 V2.3 含检索节点，复现时须另行配置数据集。

| 版本 | 原始文件名 | 节点 / 连线 |
|---|---|---|
| [v1](history/storyglow-v1.ifpkg) | 拾光故事+AI+·+V1+四分支独立追问版.ifpkg | 13 / 16 |
| [v2](history/storyglow-v2.ifpkg) | 拾光故事+AI+·+V2+自然对话与事实核对.ifpkg | 13 / 16 |
| [v2.1](history/storyglow-v2.1.ifpkg) | 拾光故事AI_V2.1_四分支自动评稿与重写.ifpkg | 20 / 24 |
| [v2.2](history/storyglow-v2.2.ifpkg) | 拾光故事AI_V2.2_四分支自动评稿与重写.ifpkg | 20 / 24 |
| [v2.3](history/storyglow-v2.3.ifpkg) | 拾光故事AI_V2.3_主动收尾与自动评稿.ifpkg | 20 / 24 |
| [v3](storyglow-v3.ifpkg) | 拾光故事 AI · V3 规范输出与追问.ifpkg | 18 / 22 |

V3 原包中的应用名与站点标题仍为「拾光故事 AI · V2.3 主动收尾与自动评稿」。归档按交付文件名标为 V3。可通过 18 个节点、无知识库检索节点、核查分支含三种状态来区分两个包。

[app.yaml](app.yaml) 直接取自 V3 原包，供 GitHub 阅读和比对。包内清单记录其 SHA-256 为 `a993e076d2201f53ae628129e7d95659fc0b953c9e4dcb5c7d8225ada0089ec0`。复现时使用原始 .ifpkg，并在独立测试应用中核对显示名称。

## 完整包的 SHA-256 校验值

```text
641b583cac5dc2825173cd1b24d41b165daa51396621b86afff3210fa2df05d6  history/storyglow-v1.ifpkg
168916808b61988ad6034f5e078bb3c548f8884c719f55170d0efe5b73b2d6aa  history/storyglow-v2.ifpkg
54df093229c45d0f98638ecd42961826d421381687e2040221ea748d56e2af9c  history/storyglow-v2.1.ifpkg
5887225f4b139627d3f520dbb2e3e61c639ba8f4b515ecc205d7e842a50815e3  history/storyglow-v2.2.ifpkg
dea2e4778824fff1bbce28916a2c24d0cefda8348ac4906608aff6013bec5506  history/storyglow-v2.3.ifpkg
7f749733c8eb236415e31f668d6a92f0d8f03f8a51c604784623cd14c42e6907  storyglow-v3.ifpkg
```
