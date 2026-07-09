# Layerize 内网部署指南

> ⚠️ **必须部署在网易内网机器**:本应用调用的 gpt-image-2 网关
> `ai.leihuo.netease.com` 仅内网可达。公网云服务器无法使用。

## 一、环境准备(目标机器)

1. 安装 Python 3.10+(本项目用 3.12)。
2. 拷贝整个 `layerize` 文件夹到目标机器。
3. 安装依赖:
   ```
   pip install -r requirements.txt
   pip install flask waitress
   ```
4. (可选)在 `layerize\.env` 写入一把**默认 Key**(没填 Key 的用户会用它):
   ```
   OPENAI_API_KEY=sk-...
   OPENAI_BASE_URL=https://ai.leihuo.netease.com/v1
   ```
   多人场景建议**不放默认 Key**,强制每人用自己的(各花各的额度)。

## 二、启动(生产模式)

- Windows:双击 **`部署上线.bat`**,或:
  ```
  set PYTHONPATH=%CD%
  python serve_prod.py
  ```
- Linux/Mac:
  ```
  export PYTHONPATH=$PWD
  python serve_prod.py
  ```

启动后控制台会打印**内网访问地址** `http://<本机内网IP>:7860`,把它发给同事即可。
端口可用环境变量 `LAYERIZE_PORT` 修改,并发线程数 `LAYERIZE_THREADS`(默认 8)。

## 三、放行端口

目标机器防火墙需放行入站 TCP `7860`(或你设的端口):
```
netsh advfirewall firewall add rule name="Layerize" dir=in action=allow protocol=TCP localport=7860
```

## 四、多用户与计费

- 每个用户在网页顶部填**自己的内网网关 Key**(存各自浏览器,随请求传后端,用完即弃,不落盘/不进日志/不进历史)。
- 谁的 Key 谁扣额度。没填则回退服务器 `.env` 的默认 Key。

## 五、运行特性 / 注意

- 单进程 + 多线程(waitress threads),多人可并发分层;任务状态在内存,**重启服务后进行中的任务会丢**(历史记录 `history.json` 会保留)。
- 每次任务输出在 `web/jobs/<job_id>/`,**会累积**(单张 PSD ~30-50MB)。定期清理:删 `web/jobs/` 下旧目录即可(历史里仍有记录但文件没了)。
- 仅建议**内网使用**。如需更稳:可挂到反向代理(nginx)、加访问口令、用 systemd / nssm 做成开机自启服务。

## 六、可选:做成常驻服务

- Windows:用 [nssm](https://nssm.cc/) 把 `python serve_prod.py` 注册为服务,开机自启。
- Linux:写 systemd unit,`ExecStart=/usr/bin/python serve_prod.py`,`WorkingDirectory=<layerize 路径>`,`Environment=PYTHONPATH=<layerize 路径>`。
