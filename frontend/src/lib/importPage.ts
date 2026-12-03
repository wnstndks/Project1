/**
 * Words of the import page (`pages/Import.tsx`) that a beginner reads first (round 2 persona
 * review): what the app does and does not do with an account, before anything is asked. No
 * model or engine name and no "끌어다 놓거나" (a phone has no dragging).
 */
export const IMPORT_TEXT = {
  title: '보유 종목 가져오기',
  /** The first line: no account link, no orders, only numbers read off a photo. */
  trust: '이 앱은 증권사·거래소 계좌에 연결하지 않고, 주문도 하지 않아요. 사진에서 숫자만 읽어요.',
  intro:
    '보유 종목 화면을 캡처해 올리거나 종목과 수량을 직접 적으면, 아래 확인 표에 모여요. 고친 뒤 한 번에 기록해요.',
  pick: '사진 고르기',
  pickHint: 'PNG·JPEG, 한 번에 최대 5장, 장당 10MB 이하',
  /** Who reads the photo, per reader, in plain words. */
  readerOutside:'사진은 숫자를 읽기 위해 바깥 AI 서비스로 보내고, 이 앱에 저장하지 않아요.',
  /** The reader is not ready (no key, local reader not running): the same line for anyone. */
  readerNotReady: '사진 읽기가 아직 준비되지 않았어요. 직접 입력으로 넣어 주세요.',
  typeIn: '직접 입력하기 ›',
  readerLocal: '사진은 이 PC에서 읽고, 컴퓨터 밖으로 보내지 않아요.',
  readerDemo: '데모 모드: 실제 사진을 읽지 않고 예시 결과를 보여 줘요.',
  reviewTitle: '2. 확인 및 수정',
  /** The commit button: `3개 종목 기록하기`. */
  commit: (n: number) => `${n}개 종목 기록하기`,
} as const
