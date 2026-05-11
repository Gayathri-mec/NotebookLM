from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class Notebook(db.Model):
    __tablename__ = "notebooks"

    id           = db.Column(db.Integer, primary_key=True)
    name         = db.Column(db.String(255),default = "Undefined" , nullable=False)
    is_important = db.Column(db.Boolean, default=False, nullable=False)
    overview = db.Column(db.Text, nullable=True)

    sources  = db.relationship("Source",  backref="notebook", lazy=True, cascade="all, delete-orphan")
    messages = db.relationship("Message", backref="notebook", lazy=True, cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id":           self.id,
            "name":         self.name,
            "is_important": self.is_important,
            "overview" : self.overview
        }


class Source(db.Model):
    __tablename__ = "sources"

    id              = db.Column(db.Integer, primary_key=True)
    notebook_id     = db.Column(db.Integer, db.ForeignKey("notebooks.id"), nullable=False)  # ← must have this
    collection_name = db.Column(db.String(255), nullable=False)
    source_type     = db.Column(db.String(50),  nullable=False)
    source_value    = db.Column(db.Text,         nullable=True)
    include         = db.Column(db.Boolean,default=False, nullable=False)

    def to_dict(self):
        return {
            "id":              self.id,
            "notebook_id":     self.notebook_id,
            "collection_name": self.collection_name,
            "source_type":     self.source_type,
            "source_value":    self.source_value,
        }


class Message(db.Model):
    __tablename__ = "messages"

    id          = db.Column(db.Integer, primary_key=True)
    notebook_id = db.Column(db.Integer, db.ForeignKey("notebooks.id"), nullable=False) 
    role        = db.Column(db.String(20), nullable=False)
    content     = db.Column(db.Text,       nullable=False)
    save_notes  = db.Column(db.Boolean,      nullable=True)
    def to_dict(self):
        return {
            "id":      self.id,
            "role":    self.role,
            "content": self.content,
            "save_notes": self.save_notes, 
        }