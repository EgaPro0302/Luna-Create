import QtQuick

Item {
    id: sky
    width: 520
    height: 184
    property bool playing: false
    property real phase: 0

    NumberAnimation on phase {
        from: 0; to: 6.28318530718
        duration: 14000
        loops: Animation.Infinite
        running: sky.playing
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
            color: "#0aba70ff"
        }
    }
    Canvas {
        anchors.fill: parent
        onPaint: {
            const ctx = getContext("2d")
            ctx.translate(width/2, height/2)
            ctx.rotate(-0.25)
            for (let i=0; i<3; i++) {
                const rx = 134 + i*42
                const ry = 35 + i*9
                ctx.beginPath()
                ctx.ellipse(-rx,-ry,2*rx,2*ry)
                ctx.strokeStyle = Qt.rgba(.76,.64,1,.46-i*.13)
                ctx.lineWidth = 1
                ctx.stroke()
            }
        }
    }
    Image {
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
            property real t: sky.phase*(3-index)+index*4.6
            z: Math.sin(t)>0 ? 1 : -1
            Rectangle {
                x: parent.width/2 + Math.cos(parent.t)*(134+parent.index*42)-width/2
                y: parent.height/2 + Math.sin(parent.t)*(35+parent.index*9)-height/2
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
