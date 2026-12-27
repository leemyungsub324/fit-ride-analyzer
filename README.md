# fit-ride-analyzer

자전거 `.fit` 파일을 브라우저 안에서만 분석하는 웹앱입니다. Streamlit 앱을 [stlite](https://github.com/whitphx/stlite)로 실행하므로 서버가 없고, 업로드한 파일은 저장되거나 전송되지 않습니다.

## 구조

| 경로 | 역할 |
|---|---|
| `app.py` | 화면 코드 (Streamlit) |
| `ride/` | .fit 읽기와 계산. Streamlit을 쓰지 않는다 |
| `tests/` | 테스트. 합성 .fit을 코드로 만들어 쓴다 |
| `index.html` | stlite로 `app.py`를 브라우저에서 실행 |

## 개발 (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\streamlit run app.py
```

배포되는 것과 같은 stlite 화면은 `.venv\Scripts\python -m http.server 8765`를 실행하고 http://localhost:8765 에서 확인한다.
합성 샘플 파일은 `.venv\Scripts\python -m tests.fit_builder samples`로 만든다.

## 개인정보

- 실제 라이딩 파일(`.fit`, `.gpx`, `.tcx`)과 거기서 뽑은 좌표는 테스트와 샘플을 포함해 커밋하지 않는다.
- `index.html`의 Content-Security-Policy가 패키지 서버 외의 연결을 막는다. 지도 타일 같은 외부 서버를 추가하지 않는다.
