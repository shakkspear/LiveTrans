import AppKit
@testable import TestOverlay

NSApplication.shared.setActivationPolicy(.prohibited)
let button = CapsuleButton(title: "Test", target: nil, action: nil)
button.frame = NSRect(x: 0, y: 0, width: 90, height: 30)
button.prefersReducedMotion = { false }
button.setPressFeedback(true)
let layer = button.layer!
precondition(abs(layer.transform.m11 - ButtonMotion.pressScale) < 0.001 && layer.opacity == ButtonMotion.pressOpacity)
let press = layer.animation(forKey: ButtonMotion.pressKey) as! CAAnimationGroup
precondition(press.duration == ButtonMotion.pressTime)
button.setPressFeedback(false)
let release = layer.animation(forKey: ButtonMotion.pressKey) as! CAAnimationGroup
precondition(release.duration == ButtonMotion.releaseTime && release.animations?.first is CASpringAnimation)
precondition(CATransform3DIsIdentity(layer.transform) && layer.opacity == 1)
button.isEnabled = false
button.setPressFeedback(true)
precondition(CATransform3DIsIdentity(layer.transform))
button.isEnabled = true
button.prefersReducedMotion = { true }
button.setPressFeedback(true)
precondition(layer.animation(forKey: ButtonMotion.pressKey) == nil && CATransform3DIsIdentity(layer.transform))
print("native buttons: press and spring, disabled, reduced motion")
