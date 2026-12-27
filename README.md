# fit-ride-analyzer

자전거 `.fit` 파일을 브라우저 안에서만 분석하는 웹앱입니다. Streamlit 앱을 [stlite](https://github.com/whitphx/stlite)로 실행하므로 서버가 없고, 업로드한 파일은 저장되거나 전송되지 않습니다.

## 구조

| 경로 | 역할 |
|---|---|
| `app.py` | 화면 코드 (Streamlit) |
| `charts.py` | Altair 그래프와 경로 지도 |
| `ride/` | .fit 읽기와 계산. Streamlit을 쓰지 않는다 |
| `tests/` | 테스트. 합성 .fit을 코드로 만들어 쓴다 |
| `index.html` | stlite로 `app.py`를 브라우저에서 실행 |

## 계산 기준

- 이동 시간: 시속 1.8km보다 빠르거나 페달을 돌린 시간. 기기의 자동 일시정지 여부와 상관없이 같은 기준을 쓴다.
- 평균: 이동 시간 기준. 파워는 0W를 포함하고, 케이던스는 페달을 돌린 시간만 센다.
- 획득고도, 열량: 기기가 저장한 값을 쓴다. 획득고도가 없으면 3m보다 작은 흔들림을 빼고 계산한다.
- NP, TSS, 최대 평균 파워: 정차한 시간을 빼고 이어 붙인 1초 간격 파워로 계산한다. NP는 30초 이동 평균을 쓴다.
- 파워존은 FTP의 55/75/90/105/120/150%, 심박존은 최대 심박의 50/60/70/80/90%에서 나눈다.
- 경사도: 기기 기록이 없으면 앞뒤 50m의 고도 차이로 계산한다.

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
