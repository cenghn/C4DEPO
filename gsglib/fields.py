"""Small Unicode editor state for the styled source dialog."""
class TextField:
    def __init__(self,text=''):
        self.text=text
        self.cursor=len(text)
        self.anchor=self.cursor
        self.scroll=0

    def selected(self):
        a,b=sorted((self.cursor,self.anchor))
        return self.text[a:b]

    def select_all(self):
        self.anchor,self.cursor=0,len(self.text)

    def move(self,position,extend=False):
        self.cursor=max(0,min(len(self.text),position))
        if not extend:
            self.anchor=self.cursor

    def insert(self,text):
        text=''.join(c for c in text if c not in '\r\n\t' and ord(c)>=32)
        a,b=sorted((self.cursor,self.anchor))
        self.text=self.text[:a]+text+self.text[b:]
        self.move(a+len(text))

    def backspace(self):
        if self.selected():
            self.insert('')
        elif self.cursor:
            self.anchor=self.cursor-1
            self.insert('')

    def delete(self):
        if self.selected():
            self.insert('')
        elif self.cursor<len(self.text):
            self.anchor=self.cursor+1
            self.insert('')
