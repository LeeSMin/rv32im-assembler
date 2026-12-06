# 검증 과정 및 결과

## 제공 예제의 문법 사용 현황

| 예제 | 실제 명령 | 가상 명령과 축약형 | 지시어와 대표 표현식 |
| --- | --- | --- | --- |
| 1 스톱워치 | add, addi, andi, beq, bne, divu, jal, lbu, lw, mret, or, remu, slli, srli, sw, xori | beqz, csrr, csrs, csrsi, csrw, j, jal label, la, li, ret | .align, .byte, .data, .equ, .global, .text, .word / `(1 << IRQ_TIMER) \| (1 << IRQ_KEY)`, `0x80000000 \| IRQ_KEY` |
| 2 반응 속도 측정기 | add, addi, andi, bgeu, divu, jal, lbu, lw, mul, or, remu, sb, slli, srli, sub, sw | beqz, bleu, bnez, j, jal label, la, li, mv, ret | .align, .asciz, .byte, .data, .equ, .global, .text / `'0'`, 문자열의 `\n` |
| 3 VGA 공 튀기기 | add, addi, andi, blt, bltu, divu, jal, lbu, lhu, lw, mul, remu, sb, sh, slli, sw, xori | beqz, bgtz, bnez, j, jal label, la, li, mv, ret | .align, .asciz, .data, .equ, .global, .half, .text, .word / `SCREEN_H * 512 / 4` |
| 4 UART 명령 해석기 | add, addi, and, andi, beq, bgeu, bne, bltu, divu, jal, lbu, lhu, lw, mret, mul, or, ori, remu, sb, slli, srli, sub, sw, xori | beqz, bgtu, bltz, bnez, csrr, csrs, csrsi, csrw, j, jal label, la, li, mv, ret | .align, .ascii, .asciz, .byte, .data, .equ, .global, .space, .text, .word / `1 << IRQ_TIMER`, `-'a' + 10`, `-'0'` |

제공 예제 네 파일을 ZIP에서 꺼내 원본 바이트와 모두 일치함을 확인했다. 과제 PDF 21쪽의 스위치·LED 예제도 재현해 검사했다. 제공된 강의 PDF에서 관련 RV32 명령어와 CPUlator 이름을 검색했으며, 현재 검증 목록에는 실행 가능한 소스를 확보한 위 다섯 예제를 수록했다.

## 실행한 자동 검사

Python 3.14에서 `python -B -m unittest discover -s tests -v`를 실행했다. **16개 성공, 0개 실패**다. 출제 범위의 56개 실제 명령을 모두 예상 기계어와 비교했고, 가상 명령, signed immediate 및 분기·점프 거리의 경계, 전방·후방 참조, 섹션 정렬, 미정의·중복 심볼, 오류 시 출력 파일 처리도 검사했다.

| 소스 | 생성한 이미지 크기 | 바이너리와 대조한 리스팅 명령 | 다시 디코딩한 분기·점프 | 어셈블 | CPUlator |
| --- | ---: | ---: | ---: | --- | --- |
| `asm_example1.s` | 716 B | 170 | 22 | 성공 | 실행 미확인 |
| `asm_example2.s` | 796 B | 166 | 27 | 성공 | 실행 미확인 |
| `asm_example3.s` | 884 B | 200 | 27 | 성공 | 실행 미확인 |
| `asm_example4.s` | 2380 B | 479 | 119 | 성공 | 실행 미확인 |
| `switch_led.s` | 68 B | 16 | 2 | 성공 | 실행 미확인 |

각 열의 리스팅 명령은 해당 주소의 바이너리에서 little-endian으로 읽은 값과 일치했다. 예제의 B·J 명령 비트에서 오프셋을 다시 복원했으며, 계산한 대상 주소가 리스팅의 명령 주소에 있는지 확인했다. 독립 어셈블러 비교와 CPUlator 실행은 수행하지 못했다. 이 환경에서 CPUlator와 PyPI에 HTTPS 연결이 되지 않았고, `pytest` 설치가 실패해 같은 테스트를 표준 라이브러리로 실행했다.

## 오류와 수정 과정

1. VGA 예제 194행의 `SCREEN_H * 512 / 4`에서 첫 실행이 실패했다. 표현식 파서에 정수 나눗셈과 0으로 나누기 진단을 추가했다. 원본을 다시 어셈블해 884바이트 이미지를 생성했고, 곱셈·나눗셈 우선순위와 음수 절삭을 자동 테스트에 포함했다.
2. 첫 전체 테스트에서 숫자 CSR 번호와 즉시값의 경계 테스트 하나가 실패했다. ISA의 `csrrsi` `funct3=110`을 기준으로 필드를 다시 계산해 테스트의 기대값을 `0xFFFFE073`으로 수정했다. 전체 테스트를 다시 실행해 통과했다.
3. PDF 11쪽의 단일 피연산자 `jal` 표기를 실제 예제 호출 방식과 대조했다. 복귀 주소 레지스터로 `ra`를 선택했고, `jal label`과 명시적 `jal ra,label`의 출력이 같은지 테스트했다.

## CPUlator 확인 및 두 예제 영상 순서

README의 Raw 적재 절차로 각 이미지의 PC를 `0x00010000`에 설정한다. 어셈블 명령, `.bin` 파일 선택, PC 설정, 관찰할 장치 화면이 차례로 영상에 나오도록 진행한다.

- **영상 1 — 스톱워치.** `asm_example1.s`를 어셈블하고 적재한다. HEX에 0이 표시되는 것을 확인한 뒤 KEY0을 눌렀다 떼어 시작한다. 시간이 증가하는 모습과 LEDR0을 보여 준다. KEY0으로 정지한 뒤 KEY1로 0으로 초기화한다.
- **영상 2 — VGA 공 튀기기.** `asm_example3.s`를 어셈블하고 적재한다. 공의 이동과 벽 충돌을 보여 준다. SW2–0을 바꿔 속도를 조절하고 KEY0으로 색을 바꾼다. KEY1로 충돌 횟수가 초기화되는 것을 보여 준다.
- **반응 속도 측정기.** LEDR9가 켜진 뒤 KEY0을 눌렀다 떼어 숫자가 HEX와 JTAG UART에 표시되는지 확인한다. 다음 라운드에서는 LED가 켜지기 전에 KEY0을 눌러 `FAIL`을 확인한다.
- **UART 명령 해석기.** JTAG UART에 `HELP`, `LED 0x155`, `HEX 1234`, `SW`, `TIMER 500`을 차례로 입력해 출력과 장치를 확인한다. `TIMER 0`으로 토글이 멈추는지 확인한다.
- **스위치·LED.** SW를 바꿀 때 LEDR이 따라가는지, 메모리의 `count`가 증가하는지 확인한다.

두 영상의 링크와 GitHub 저장소 링크를 [과제 제출 폼](https://forms.gle/Gn97oiMSFCUqy1iD7)에 제출한다.
