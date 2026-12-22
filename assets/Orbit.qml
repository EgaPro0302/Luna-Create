import QtQuick

Item {
    id: sky
    width: 520
    height: 184
    property bool playing: false
    property real phase: 0
    property string mode: "idle"
    property bool reduced: false
    property bool inIntro: false
    property bool hideDisk: false
    property real clockSeconds: 0
    property real velocity: mode === "thinking" ? 2.8 : mode === "generating" ? 2 : 1
    Behavior on velocity { NumberAnimation { duration: 230 } }
    Timer {
        running: sky.mode === "complete" || sky.mode === "error"
        interval: 600
        onTriggered: sky.mode = "idle"
    }

    FrameAnimation {
        running: sky.playing && !sky.reduced && !sky.inIntro
        onTriggered: {
            sky.clockSeconds += Math.min(frameTime, .05)*sky.velocity
            sky.phase = sky.clockSeconds*.448799 % (2*Math.PI)
        }
    }
    Repeater {
        model: 54
        Rectangle {
            required property int index
            x: (index * 97 + 31) % 512
            y: 7 + (index * index * 19 + 21 * index) % 164
            width: index % 8 === 0 ? 3 : 1.5
            height: width
            radius: width
            color: index % 3 ? "#d9c6ff" : "#b3baff"
            opacity: 0.18 + 0.35 * (1 + Math.cos(index * 2.7 + sky.phase))
        }
    }
    Repeater {
        model: 4
        Rectangle {
            required property int index
            anchors.centerIn: parent
            width: 142 + index * 13
            height: width
            radius: width / 2
            color: sky.mode === "error" ? "#22fc6087" : sky.mode === "complete" ? "#28c99cff" : sky.mode === "idle" ? "#0eba70ff" : "#1bb989ff"
            Behavior on color { ColorAnimation { duration: 190 } }
            opacity: .76+.23*Math.sin(sky.phase*3-index*(sky.mode === "generating" ? 1 : .15))
        }
    }
    Repeater {
        model: 2
        Canvas {
            required property int index
            anchors.fill: parent
            z: index ? 1 : 0
            visible: !index || !sky.hideDisk
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                ctx.translate(width/2,height/2)
                ctx.rotate(-.247)
                for (let i=0; i<3; i++) {
                    const rx = [132,172,214][i]
                    ctx.save()
                    ctx.scale(rx,rx*.225)
                    ctx.beginPath()
                    ctx.arc(0,0,1,index ? 0 : Math.PI,index ? Math.PI : 2*Math.PI)
                    ctx.restore()
                    ctx.strokeStyle = index ? Qt.rgba(.91,.85,1,.73-i*.11) : Qt.rgba(.75,.62,1,.39-i*.075)
                    ctx.lineWidth = index ? 1.2 : 1
                    ctx.stroke()
                }
            }
        }
    }
    Image {
        visible: !sky.hideDisk
        z: .5
        anchors.centerIn: parent
        width: 151; height: width
        sourceSize: Qt.size(320,320)
        source: "luna.svg"
        smooth: true
        rotation: 3*Math.sin(sky.phase)
    }
    Repeater {
        model: 3
        Item {
            required property int index
            anchors.fill: parent
            rotation: -14.324
            property real t: [3.04,5.34,.66][index] - sky.clockSeconds*[1.11,.88,.69][index]
            z: Math.sin(t)>0 ? 2 : 0
            visible: !sky.hideDisk || Math.sin(t)<=0
            Rectangle {
                x: parent.width/2 + Math.cos(parent.t)*[132,172,214][parent.index]-width/2
                y: parent.height/2 + Math.sin(parent.t)*(.225*[132,172,214][parent.index])-height/2
                width: 14-parent.index*2
                height: width
                color: "#406f5bff"
                radius: width/2
                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width*.44; height: width; radius: width
                    color: "#eee6ff"
                }
            }
        }
    }
}
