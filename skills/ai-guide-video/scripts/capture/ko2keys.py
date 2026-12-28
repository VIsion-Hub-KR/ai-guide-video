"""한글 문장을 두벌식 자판 키 문자열로 바꾼다. 가상 맥 입력 소스가 '한'일 때 vmctl type에 넘긴다.
영문자는 한글로 바뀌므로 쓰지 않는다. 숫자·공백·기호는 그대로 둔다."""
import sys
CHO = "rRseEfaqQtTdwWczxvg"
JUNG = ["k","o","i","O","j","p","u","P","h","hk","ho","hl","y","n","nj","np","nl","b","m","ml","l"]
JONG = ["","r","R","rt","s","sw","sg","e","f","fr","fa","fq","ft","fx","fv","fg","a","q","qt","t","T","d","w","c","z","x","v","g"]
def keys(s):
    out = []
    for ch in s:
        c = ord(ch)
        if 0xAC00 <= c <= 0xD7A3:
            i = c - 0xAC00
            out.append(CHO[i // 588] + JUNG[(i % 588) // 28] + JONG[i % 28])
        elif ch.isascii() and ch.isalpha():
            raise SystemExit(f"영문자 {ch!r}는 한글 입력 상태에서 바뀝니다")
        else:
            out.append(ch)
    return "".join(out)
if __name__ == "__main__":
    print(keys(" ".join(sys.argv[1:])))
