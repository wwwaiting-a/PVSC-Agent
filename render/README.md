# 车辆 3D 渲染工具（可选）

`actual.html` / `actual.ts` 复用系统 `frontend/src/three/props.ts` 的 `buildCar`，
用于生成 `docs/vehicles-3d/` 中的车辆图。它不参与主应用启动。

首次使用：

```powershell
cd frontend
npm install
npx esbuild ..\render\actual.ts --bundle --format=esm --outfile=..\render\actual.js --platform=browser --target=es2020
cd ..
python -m http.server 8123
```

然后打开：

```text
http://127.0.0.1:8123/render/actual.html?code=TESLA-M3
```

`actual.js` 是生成产物，已加入 `.gitignore`，不需要提交。
