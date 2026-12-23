import math
import sys
from PySide6.QtCore import Qt,QTimer,QPointF,QRectF,QPropertyAnimation,QEasingCurve,Property
from PySide6.QtGui import QColor,QPainter,QPen,QPolygonF,QFont
from PySide6.QtWidgets import (QApplication,QWidget,QPushButton,QComboBox,QLineEdit,QLabel,QPlainTextEdit,
    QCheckBox,QHBoxLayout,QVBoxLayout,QMessageBox,QInputDialog,QFrame)
from .bridge import Bridge,pointer_layout,LIVE_NOTICE

FLOAT = Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.Tool
STYLE = """
QFrame#card {background:#111922; border:1px solid #37444f; border-radius:23px}
QWidget {color:#eaf3f4;font:14px 'Segoe UI'}
QLabel {background:transparent}
QLabel#brand {font:bold 17px 'Segoe UI'; color:#78efd4}
QLabel#model {font:12px 'Segoe UI';color:#91b5c1}
QPushButton,QComboBox,QLineEdit {border:none;background:#22303f;padding:8px;border-radius:11px}
QPushButton:hover {background:#34465a}
QPushButton#send {background:#7de9d3;color:#091b22;font-weight:bold}
QPushButton#stop {background:#612b38;color:#ffb8be}
QLineEdit {padding:12px;background:#192533}
"""


class Glass(QWidget):
    def __init__(self):
        super().__init__(None,FLOAT|Qt.WindowTransparentForInput|Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.posn = QPointF(15,15)
        self.animation = QPropertyAnimation(self,b"point")
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.clear = QTimer(self,singleShot=True)
        self.clear.timeout.connect(self.hide)

    def setpoint(self,point):
        self.posn = point
        self.update()

    point = Property(QPointF,lambda self:self.posn,setpoint)

    def show_target(self,elements,point,label,mode):
        region = QApplication.primaryScreen().virtualGeometry()
        self.setGeometry(region)
        self.elements,self.label = elements,label
        self.color = QColor("#ff5c70" if mode=="warning" else "#70ffe0")
        self.dest = QPointF(*point)-QPointF(region.topLeft())
        self.animation.stop()
        self.animation.setStartValue(self.posn)
        self.animation.setEndValue(self.dest)
        self.animation.setDuration(230)
        self.show()
        if sys.platform=="win32":
            import win32gui
            h = int(self.winId())
            win32gui.SetWindowLong(h,-20,win32gui.GetWindowLong(h,-20)|0x80020|0x08000000)
        elif sys.platform=="darwin":
            import objc
            objc.objc_object(c_void_p=int(self.winId())).window().setIgnoresMouseEvents_(True)
        self.animation.start()
        self.clear.start(120000 if mode=="warning" else 3600)

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for box in self.elements:
            rect = QRectF(box["x"]-self.x(),box["y"]-self.y(),box["width"],box["height"])
            for w,alpha in ((12,25),(6,50),(2,240)):
                hue = QColor(self.color)
                hue.setAlpha(alpha)
                p.setPen(QPen(hue,w))
                p.drawRoundedRect(rect,7,7)
        p.setPen(QPen(self.color,3))
        p.drawLine(self.dest+QPointF(60,-45),self.dest)
        p.translate(self.posn)
        p.setBrush(self.color)
        p.drawPolygon(QPolygonF([QPointF(),QPointF(21,-3),QPointF(11,-10),QPointF(8,-21)]))
        p.setFont(QFont("Segoe UI",11))
        width = min(480,p.fontMetrics().horizontalAdvance(self.label)+32)
        x = 30 if self.posn.x()+width+32<self.width() else -width-15
        rect = QRectF(x,16 if self.posn.y()<52 else -47,width,34)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(rect,16,16)
        p.setPen(QColor("#0c1820"))
        p.drawText(rect,Qt.AlignCenter,self.label)
        p.end()


class PerchPointer(QWidget):
    def __init__(self):
        super().__init__(None,FLOAT|Qt.WindowTransparentForInput|Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFixedSize(220,80)
        self.clear = QTimer(self,singleShot=True)
        self.clear.timeout.connect(self.hide)

    def track(self,point,label):
        from PySide6.QtCore import QPoint
        self.clear.stop()
        # Qt reports device-independent coordinates on scaled displays.
        pos = QPoint(*point)
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        r = screen.geometry()
        x,y,self.cx,self.cy,self.bx,self.by = pointer_layout(
            (pos.x(),pos.y()),(r.left(),r.top(),r.right()+1,r.bottom()+1))
        self.label = label
        self.move(x,y)
        self.show()
        self.update()

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark = QColor("#0a1922")
        color = QColor("#ffda80" if self.label.endswith(("Click","Drag","Scroll","Activate","Type","Shortcut")) else "#6cffe0")
        center = QPointF(self.cx,self.cy)
        for width,ink in ((6,dark),(3,color)):
            p.setPen(QPen(ink,width))
            p.drawEllipse(center,15,15)
        p.setPen(QPen(dark,2))
        p.setBrush(color)
        p.drawPolygon(QPolygonF([center,center+QPointF(6,24),center+QPointF(11,14),center+QPointF(23,11)]))
        box = QRectF(self.bx,self.by,168,32)
        p.drawRoundedRect(box,16,16)
        p.setFont(QFont("Segoe UI",10,QFont.Bold))
        p.drawText(box,Qt.AlignCenter,self.label)
        p.end()


class HUD(QWidget,Bridge):
    def __init__(self,control):
        QWidget.__init__(self,None,FLOAT)
        Bridge.__init__(self)
        self.control = control
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.glass = Glass()
        self.pointer_window = PerchPointer()
        outer = QVBoxLayout(self)
        card = QFrame(objectName="card")
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18,13,18,16)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.brand = QLabel("◈  PERCH",objectName="brand")
        row.addWidget(self.brand)
        row.addStretch()
        def button(text,callback,style=""):
            b = QPushButton(text,objectName=style)
            b.clicked.connect(lambda:callback())
            return b
        self.mic = button("Start Live",control.toggle)
        row.addWidget(self.mic)
        self.speed = QComboBox()
        self.speed.addItems(["balanced","deliberate","fast"])
        self.speed.currentTextChanged.connect(control.speed)
        row.addWidget(self.speed)
        self.guide = QCheckBox("Guide")
        row.addWidget(self.guide)
        row.addWidget(button("Stop",control.stop,"stop"))
        row.addWidget(button("×",self.close))
        self.model = QLabel("OpenRouter  /  Text mode",objectName="model")
        layout.addWidget(self.model)
        self.message = QLabel("Alt + Shift + Space   ·   Ctrl + Shift + Esc to stop")
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.message.setMaximumHeight(180)
        layout.addWidget(self.message)
        bottom = QHBoxLayout()
        self.input = QLineEdit(placeholderText="Ask or describe a task…")
        self.input.returnPressed.connect(self.send)
        bottom.addWidget(self.input)
        self.run_button = button("Run  ↵",self.send,"send")
        bottom.addWidget(self.run_button)
        layout.addLayout(bottom)
        self.notice = QLabel(LIVE_NOTICE)
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet("color:#a6c8d3;font-size:12px")
        layout.addWidget(self.notice)
        self.review_text = QCheckBox("Review text")
        layout.addWidget(self.review_text)
        self.human = QCheckBox("Human Mode")
        self.human.setChecked(sys.platform=="win32")
        self.human.setVisible(sys.platform=="win32")
        self.human.toggled.connect(control.human_mode)
        layout.addWidget(self.human)
        self.budget = QLabel()
        self.budget.setStyleSheet("color:#ffda80")
        self.budget.hide()
        layout.addWidget(self.budget)
        self.review_layout = layout
        self.review = None
        self.setFixedWidth(565)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.drain)
        self.timer.start(16)

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.windowHandle().startSystemMove()

    def show_review(self,text,finish):
        self.review = QFrame()
        panel = QVBoxLayout(self.review)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText(text)
        details.setMaximumHeight(145)
        panel.addWidget(details)
        buttons = QHBoxLayout()
        panel.addLayout(buttons)
        for label,choice in (("Cancel",False),("Approve this step",True)):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False,value=choice:finish(value))
            buttons.addWidget(button)
        self.review_layout.addWidget(self.review)
        self.adjustSize()

    def hide_review(self):
        if self.review:
            self.review.hide()
            self.review.deleteLater()
            self.review = None
        self.glass.hide()
        self.adjustSize()

    def mic_off(self):
        self.mic.setText("Start Live")
        self.notice.show()
        self.mic.setEnabled(not (self.last_seconds or self.live_wait))

    def show_budget(self,seconds):
        self.budget.setText(self.wait_message())
        self.budget.show()
        self.run_button.setEnabled(not seconds)
        self.mic.setEnabled(not (seconds or self.live_wait) or self.control.live)
        self.adjustSize()

    def send(self):
        if self.control.submit(self.input.text(),review=self.review_text.isChecked()):
            self.input.clear()

    def summon(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def question(self,text):
        box = QMessageBox(QMessageBox.Warning,"Perch · Review",text,
                          QMessageBox.Yes|QMessageBox.Cancel,self)
        box.setTextFormat(Qt.PlainText)
        box.setDefaultButton(QMessageBox.Cancel)
        answer = box.exec()==QMessageBox.Yes
        self.glass.hide()
        return answer

    def draw(self,*args):
        self.glass.show_target(*args)

    def move_pointer(self,point,label):
        self.pointer_window.track(point,label)

    def end_pointer(self,immediate):
        if immediate:
            self.pointer_window.hide()
        else:
            self.pointer_window.clear.start(380)

    def display(self,text,model):
        if not (self.last_seconds or self.live_wait):
            self.budget.hide()
        self.guide.setEnabled(not self.control.live)
        self.human.setEnabled(not self.control.live)
        self.message.setText(text)
        self.mic.setText("Mute" if self.control.live else "Start Live")
        self.mic.setEnabled(self.control.live or not (self.last_seconds or self.live_wait))
        if model:
            self.model.setText(("HANDS-FREE  /  " if self.control.live and self.control.hands_free else "")+model)
        self.adjustSize()
        self.reposition()

    def password(self):
        return QInputDialog.getText(self,"Perch","OpenRouter API key · memory only",QLineEdit.Password)[0]

    def guide_mode(self):
        return self.guide.isChecked()

    def closeEvent(self,event):
        self.control.stop()
        QApplication.quit()


def launch(control):
    app = QApplication([])
    window = HUD(control)
    window.show()
    control.attach(window)
    return app.exec()
