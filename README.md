# rv32im-assembler

Python 3으로 구현한 RV32IM 2패스 어셈블러입니다. 단일 `.s` 파일을 읽고 CPUlator의 RISC-V DE10-Lite 시스템에 주소 `0x00010000`부터 적재할 raw 바이너리를 만듭니다.

## 제출 영상

1. [공통 어셈블 영상](https://youtu.be/SlytW1l1Sxo) — PowerShell에서 예제 1과 3을 어셈블하고, 생성된 바이너리 파일명과 크기를 확인합니다.
2. [예제 1 스톱워치](https://youtu.be/VHWsaTzaZF4) — `asm_example1.bin`을 CPUlator에 적재하고 HEX의 시간 증가와 초기화를 확인합니다.
3. [예제 3 VGA 공 튀기기](https://youtu.be/wQ6sszYVpOQ) — `asm_example3.bin`을 CPUlator에 적재하고 VGA의 공 이동과 색 변화를 확인합니다.

제공 예제 4개는 모두 어셈블에 성공했습니다. 자동 테스트 결과와 예제별 CPUlator 확인 상태는 [검증 과정 및 결과](docs/verification.md)에 정리했습니다.

## 설치와 실행

Python 3.10 이상이 필요합니다. 어셈블러 실행에는 Python 표준 라이브러리만 사용합니다.

```powershell
python assembler.py examples/asm_example1.s --listing
```

기본 출력은 입력 파일과 같은 폴더의 `asm_example1.bin`입니다. `--listing`을 지정하면 같은 이름의 `.lst`에 주소, 실제 기계어, 원본 소스와 심볼 표를 기록합니다. 출력 위치를 지정하려면 `--output`을 사용합니다.

```powershell
New-Item -ItemType Directory -Force .work
python assembler.py examples/asm_example3.s --listing --output .work/asm_example3.bin
```

- 입력은 UTF-8 어셈블리 소스입니다. RV32I·M·Zicsr 및 지정된 특권 명령 56개, 가상 명령, 섹션 및 데이터 지시어, 정수 표현식을 지원합니다.
- `.bin`은 `.text`, 16바이트 정렬에 필요한 0 패딩, `.data`를 이어 붙인 little-endian 이미지입니다. `.bss`의 주소와 크기는 심볼에 반영됩니다.
- 소스 오류는 `파일명:줄 번호: 원인` 형식과 종료 코드 `1`로 알려 줍니다.

## 테스트

```powershell
python -m pip install pytest
python -B -m pytest -o cache_dir=.work/pytest-cache
```

설치 없이 같은 테스트를 실행하려면 `python -B -m unittest discover -s tests -v`를 사용합니다.

## CPUlator에서 실행

1. [CPUlator RISC-V DE10-Lite](https://cpulator.01xz.net/?sys=rv32-de10-lite)를 열고 실행을 멈춘 상태에서 **Memory** 탭의 오른쪽 위 사이드바를 엽니다.
2. 파일 형식을 **Raw**로 선택하고 시작 주소 `0x00010000`을 입력합니다. **Load from file**을 눌러 이 어셈블러가 만든 `.bin`을 선택합니다.
3. **Registers**에서 `pc` 값을 클릭해 `0x00010000`을 입력하고 Enter를 누릅니다. **Disassembly**의 첫 기계어를 `.lst` 첫 줄과 비교한 뒤 **Continue**로 실행합니다.
4. raw 이미지에 ELF 섹션 정보가 없어 코드 구역 또는 코드 변경 검사로 정지하면 **Settings → Debugging Checks**에서 해당 검사만 해제하고 PC 및 적재 주소를 확인한 뒤 다시 실행합니다. 각 예제는 새 세션에서 적재합니다.

Memory 파일 적재, 레지스터 수정, 디버거 검사에 대한 설명은 [CPUlator 공식 문서](https://cpulator.01xz.net/doc/)에 있습니다.

## 저장소 구성

- `assembler.py`와 `rv32im/`에는 CLI, 섹션 배치, 파서와 명령어 인코더가 있습니다.
- `examples/`에는 제공 ZIP 원본 4개와 PDF의 스위치·LED 예제가 있습니다.
- `tests/`에는 명령별 인코딩, 경계값, 오류 처리, 예제 어셈블을 확인하는 테스트가 있습니다.
- [구현 상세](docs/implementation.md), [검증 과정 및 결과](docs/verification.md), [AI 사용 기록](docs/ai_prompts.md)
